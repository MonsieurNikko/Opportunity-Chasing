"""Serveur HTTP local de la salle de réunion : sert frontend/ et pilote une réunion à la fois sur 127.0.0.1:8765.

Appelé par `Ouvrir la salle.cmd` ou `uv run -m backend.serveur`. Avec `--telephone`, écoute aussi sur l'adresse du réseau local, avec code d'accès.
N'exécute aucune logique métier : il délègue la réunion à un sous-processus backend.reunion et lit backend.journal."""

from __future__ import annotations

import atexit
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs, urlparse
import urllib.request
import webbrowser

from backend import reglages, reunion, suite, textes
from backend.chemins import FRONTEND, RACINE, REUNIONS
from backend.journal import Journal, evenements, passees
from backend.processus import arreter, ouvrir

PORT = 8765
MARQUE = 'name="application-name" content="Opportunity Chasing"'  # dans index.html : reconnaît une salle déjà ouverte
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".woff2": "font/woff2", ".json": "application/json; charset=utf-8", ".jsonl": "application/x-ndjson; charset=utf-8", ".svg": "image/svg+xml"}
ID = re.compile(r"\d{8}-\d{6}")
CODE_DUREE, CODE_ESSAIS = 300, 5  # secondes de validité du code d'accès, essais ratés permis en tout
DECOR = ("/style.css", "/vendor/bricolage.woff2", "/icone.svg")  # tout ce que lit un appareil sans session, avec la page du code


def fichiers() -> dict:
    """Seuls fichiers servis. Relu à chaque demande : une langue ajoutée marche sans redémarrer."""
    return {"/" + f.relative_to(FRONTEND).as_posix(): f for f in FRONTEND.rglob("*") if f.suffix in TYPES} | {"/": FRONTEND / "index.html"}


class Salle:
    """Une seule réunion à la fois."""

    def __init__(self):
        self.verrou, self.processus, self.id = threading.Lock(), None, None

    def en_cours(self) -> str | None:
        return self.id if self.processus and self.processus.poll() is None else None

    def lancer(self, question, montant) -> str:
        with self.verrou:
            if self.en_cours():
                raise RuntimeError(textes.dire("deja_en_cours"))
            if self.processus and not arreter(self.processus):  # reste de la réunion d'avant
                raise RuntimeError(textes.dire("arret_impossible"))
            reglages.actuels.cache_clear()
            reglages.actuels()  # une erreur dans reglages.toml s'affiche dans la page, avant de lancer
            id_ = reunion.creer(question, montant)
            with (REUNIONS / id_ / "erreurs.txt").open("w", encoding="utf-8") as erreurs:
                self.processus = ouvrir(
                    [sys.executable, "-X", "utf8", "-m", "backend.reunion", "lancer", id_], cwd=RACINE, stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL, stderr=erreurs)
            self.id = id_
            return id_

    def regler(self, demande: dict) -> None:
        with self.verrou:
            if self.en_cours():
                raise RuntimeError(textes.dire("reglages_occupes"))
            reglages.enregistrer(demande)
            textes.langue_choisie(relire=True)

    def arreter(self) -> None:
        with self.verrou:
            if id_ := self.en_cours():
                if not arreter(self.processus):
                    raise RuntimeError(textes.dire("arret_impossible"))
                Journal(REUNIONS / id_).dire("fin", None, "arretee")

    def supprimer(self, id_: str) -> None:
        if not isinstance(id_, str) or not ID.fullmatch(id_):
            raise ValueError("demande invalide")
        with self.verrou:
            if self.en_cours() == id_:
                raise RuntimeError(textes.dire("supprimer_en_cours"))
            if not suite.VERROU.acquire(blocking=False):
                raise RuntimeError(textes.dire("suite_occupee"))
            try:
                dossier = REUNIONS / id_
                if dossier.is_symlink() or (hasattr(os.path, "isjunction") and os.path.isjunction(dossier)):
                    raise ValueError("demande invalide")
                if not dossier.is_dir():
                    raise ValueError(textes.dire("supprimer_absente"))
                if dossier.resolve().parent != REUNIONS.resolve():
                    raise ValueError("demande invalide")
                corbeille = REUNIONS / f".efface-{id_}"
                try:
                    dossier.rename(corbeille)
                except OSError:
                    raise RuntimeError(textes.dire("supprimer_occupee")) from None
                shutil.rmtree(corbeille, ignore_errors=True)
                if corbeille.exists():
                    print("Dossier effacé en partie, nouvel essai au prochain démarrage.", file=sys.stderr)
            finally:
                suite.VERROU.release()


class Acces:
    """Un code qui sert une fois, puis une seule session, valable jusqu'à l'arrêt du serveur."""

    def __init__(self):
        self.verrou, self.code, self.session = threading.Lock(), f"{secrets.randbelow(10**8):08}", secrets.token_urlsafe(32)
        self.expire, self.rates, self.utilise = time.monotonic() + CODE_DUREE, 0, False

    def ouvrir_session(self, code: str) -> str | None:
        with self.verrou:
            if self.utilise or self.rates >= CODE_ESSAIS or time.monotonic() > self.expire:
                return None
            if not secrets.compare_digest(code.encode(), self.code.encode()):
                self.rates += 1
                return None
            self.utilise = True
            return self.session

    def reconnait(self, cookies: str) -> bool:
        attendu = f"salle={self.session}".encode()
        return self.utilise and any(secrets.compare_digest(c.strip().encode(), attendu) for c in cookies.split(";"))


class Page(BaseHTTPRequestHandler):
    salle, jeton = Salle(), secrets.token_urlsafe(24)
    acces: Acces | None = None  # seulement avec --telephone
    protocol_version = "HTTP/1.1"
    timeout = 30  # une connexion muette ne garde pas un fil ouvert

    def log_message(self, *_):
        pass

    def repondre(self, code: int, corps, type_="application/json; charset=utf-8", entetes={}):
        if not isinstance(corps, bytes):
            corps = json.dumps(corps, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        for k, v in {"Content-Type": type_, "Content-Length": str(len(corps)), "Cache-Control": "no-cache", "X-Frame-Options": "DENY",
                     "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                     "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'",
                     **entetes}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(corps)

    def hote_permis(self) -> bool:
        port = self.server.server_address[1]
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}", f"{self.server.server_address[0]}:{port}")

    def autorise(self) -> bool:
        """Le PC passe sans code. Il se reconnaît à l'adresse du client, jamais à l'en-tête Host, que l'appareil choisit."""
        return ipaddress.ip_address(self.client_address[0]).is_loopback \
            or bool(self.acces and self.acces.reconnait(self.headers.get("Cookie", "")))

    def page_code(self, code: int, erreur: str = ""):
        langue = textes.langue_choisie(relire=True)
        t = {k: escape(v) for k, v in textes.langue(langue)["page"].items()}
        message = t[erreur] if erreur else ""
        if abimee := textes.langue_abimee():
            message = f"{escape(textes.dire('langue_abimee', langue=abimee))} {message}".strip()
        corps = (FRONTEND / "code.html").read_text(encoding="utf-8").format(**t, langue=langue, erreur=message,
                                                                          cache="" if message else "hidden")
        # same-origin : avec no-referrer, le navigateur enverrait « Origin: null » avec le formulaire.
        self.repondre(code, corps.encode("utf-8"), TYPES[".html"], {"Referrer-Policy": "same-origin"})

    def do_GET(self):
        if not self.hote_permis():
            return self.repondre(403, {"erreur": "hôte refusé"})
        url = urlparse(self.path)
        if not self.autorise() and url.path not in DECOR:
            return self.page_code(200) if url.path == "/" else self.repondre(401, {"erreur": "code d'accès demandé"})
        if url.path == "/etat":
            q = parse_qs(url.query)
            en_cours = self.salle.en_cours()  # lu avant le journal : la page ne rate pas les dernières lignes
            id_, depuis = q.get("id", [en_cours or ""])[0], q.get("depuis", ["0"])[0]
            if id_ and not ID.fullmatch(id_) or not depuis.isdigit():
                return self.repondre(400, {"erreur": "demande invalide"})
            return self.repondre(200, {"en_cours": en_cours, "evenements": evenements(id_, int(depuis)) if id_ else []})
        if url.path == "/suite":
            id_ = parse_qs(url.query).get("id", [""])[0]
            return self.repondre(200, suite.ouvrir(REUNIONS / id_)) if ID.fullmatch(id_) else self.repondre(400, {"erreur": "demande invalide"})
        if url.path == "/discussions":
            return self.repondre(200, suite.discussions(REUNIONS))
        if url.path == "/passees":
            return self.repondre(200, passees())
        if url.path == "/reglages":
            try:
                r = reglages.charger()
                return self.repondre(200, {**reglages.choix(), "langue": r.langue,
                                           "langues": {c: textes.nom_langue(c) for c in reglages.langues()},
                                           "compte": {"devise": r.devise, "courtier": r.courtier}, "devises": reglages.DEVISES})
            except ValueError as e:
                return self.repondre(400, {"erreur": str(e)})
        if not (f := fichiers().get(url.path)):
            return self.repondre(404, {"erreur": "introuvable"})
        corps = f.read_bytes()
        if f.name == "index.html":
            code = textes.langue_choisie(relire=True)
            racine = f'lang="{code}" data-devise="{textes.reglage("devise")}" data-langue-abimee="{textes.langue_abimee()}"'
            corps = corps.replace(b"__JETON__", self.jeton.encode()).replace(b'lang="fr"', racine.encode())
        self.repondre(200, corps, TYPES[f.suffix])

    def do_POST(self):
        self.close_connection = True
        meme_origine = self.hote_permis() and self.headers.get("Origin") == f"http://{self.headers.get('Host')}"
        if meme_origine and self.path == "/code" and self.acces:
            return self.entrer()
        if not meme_origine or not self.autorise() \
                or not secrets.compare_digest(self.headers.get("X-Jeton", "").encode(), self.jeton.encode()):
            return self.repondre(403, {"erreur": textes.dire("demande_refusee")})
        try:
            taille = int(self.headers.get("Content-Length", 0))
            if not 0 <= taille <= 10_000:
                raise ValueError("demande trop longue")
            d = json.loads(self.rfile.read(taille) or b"{}")
            if self.path == "/lancer":
                return self.repondre(200, {"id": self.salle.lancer(str(d.get("question", "")), d.get("montant"))})
            if self.path == "/suite":
                if not ID.fullmatch(str(d.get("id", ""))):
                    raise ValueError("demande invalide")
                return self.repondre(200, suite.demander(REUNIONS / d["id"], str(d.get("question", ""))))
            if self.path == "/reglages":
                self.salle.regler(d)
                return self.repondre(200, {"ok": True})
            if self.path == "/arreter":
                self.salle.arreter()
                return self.repondre(200, {"ok": True})
            if self.path == "/supprimer":
                self.salle.supprimer(d.get("id"))
                return self.repondre(200, {"ok": True})
        except (ValueError, AttributeError, RuntimeError, OSError) as e:
            return self.repondre(400, {"erreur": str(e)})
        self.repondre(404, {"erreur": "introuvable"})

    def entrer(self):
        """Formulaire de la page du code : la seule demande sans jeton."""
        try:
            taille = int(self.headers.get("Content-Length", 0))
            code = parse_qs(self.rfile.read(taille).decode()).get("code", [""])[0] if 0 <= taille <= 200 else ""
        except ValueError:
            code = ""
        if not (session := self.acces.ouvrir_session("".join(code.split()))):
            return self.page_code(403, "code_refuse")
        self.repondre(303, b"", TYPES[".html"], {"Location": "/", "Set-Cookie": f"salle={session}; HttpOnly; SameSite=Strict; Path=/"})


class Serveur(ThreadingHTTPServer):
    allow_reuse_address = False  # sous Windows, True laisserait deux serveurs sur le même port
    daemon_threads = True


def adresse_reseau() -> str | None:
    """L'adresse de ce PC sur le réseau local. « Connecter » une prise UDP choisit la carte sans rien envoyer."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            ip = ipaddress.ip_address(s.getsockname()[0])
    except OSError:
        return None
    return str(ip) if ip.is_private and not ip.is_loopback and not ip.is_unspecified else None  # jamais sur une adresse publique


def nettoyer_effaces() -> None:
    if not REUNIONS.is_dir():
        return
    for d in REUNIONS.glob(".efface-*"):
        if d.is_dir() and not d.is_symlink() and not (hasattr(os.path, "isjunction") and os.path.isjunction(d)):
            shutil.rmtree(d, ignore_errors=True)


def main() -> int:
    nettoyer_effaces()
    telephone = "--telephone" in sys.argv
    url = f"http://127.0.0.1:{PORT}/"
    try:
        s = Serveur(("127.0.0.1", PORT), Page)
    except OSError:
        with urllib.request.urlopen(url, timeout=5) as r:
            if MARQUE not in r.read().decode("utf-8", "replace"):
                print(f"Le port {PORT} est pris par un autre programme.")
                return 1
        if telephone:
            print("Une salle est déjà ouverte. Ferme sa fenêtre, puis relance avec --telephone.")
            return 1
        webbrowser.open(url)  # déjà ouverte : on y retourne
        return 0
    if telephone:
        ip = adresse_reseau()
        try:
            if not ip:
                raise OSError("aucune adresse de réseau local trouvée")
            reseau = Serveur((ip, PORT), Page)
        except OSError as e:
            s.server_close()
            print(f"Accès téléphone impossible : {e}")
            return 1
        Page.acces = Acces()
        threading.Thread(target=reseau.serve_forever, daemon=True).start()
    if abimee := textes.langue_abimee():
        print(textes.dire("langue_abimee", langue=abimee))
    atexit.register(Page.salle.arreter)
    if "--sans-navigateur" not in sys.argv:
        webbrowser.open(url)
    print(f"Salle de réunion : {url}\nLaisse cette fenêtre ouverte. Ferme-la pour tout arrêter.")
    if telephone:
        print(f"\nSur le téléphone (même réseau) : http://{ip}:{PORT}/\nCode d'accès : {Page.acces.code}\n"
              f"Il sert une seule fois, pendant {CODE_DUREE // 60} minutes. Pour un nouveau code, relance le programme.\n"
              "La connexion n'est pas chiffrée : seulement sur un réseau de confiance.", flush=True)
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
