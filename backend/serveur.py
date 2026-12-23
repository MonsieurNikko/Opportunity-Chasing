"""Serveur HTTP local de la salle de réunion : sert frontend/ et pilote une réunion à la fois sur 127.0.0.1:8765.

Appelé par `Ouvrir la salle.cmd` ou `uv run -m backend.serveur`.
N'exécute aucune logique métier : il délègue la réunion à un sous-processus backend.reunion et lit backend.journal."""

from __future__ import annotations

import atexit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import secrets
import subprocess
import sys
import threading
from urllib.parse import parse_qs, urlparse
import urllib.request
import webbrowser

from backend import reglages, reunion, textes
from backend.chemins import FRONTEND, RACINE, REUNIONS
from backend.journal import Journal, evenements, passees
from backend.processus import arreter, ouvrir

PORT = 8765
MARQUE = 'name="application-name" content="Opportunity Chasing"'  # dans index.html : reconnaît une salle déjà ouverte
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".woff2": "font/woff2", ".json": "application/json; charset=utf-8", ".jsonl": "application/x-ndjson; charset=utf-8", ".svg": "image/svg+xml"}
ID = re.compile(r"\d{8}-\d{6}")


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

    def arreter(self) -> None:
        with self.verrou:
            if id_ := self.en_cours():
                if not arreter(self.processus):
                    raise RuntimeError(textes.dire("arret_impossible"))
                Journal(REUNIONS / id_).dire("fin", None, "arretee")


class Page(BaseHTTPRequestHandler):
    salle, jeton = Salle(), secrets.token_urlsafe(24)
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def repondre(self, code: int, corps, type_="application/json; charset=utf-8"):
        if not isinstance(corps, bytes):
            corps = json.dumps(corps, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        for k, v in {"Content-Type": type_, "Content-Length": str(len(corps)), "Cache-Control": "no-cache", "X-Frame-Options": "DENY",
                     "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                     "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(corps)

    def hote_permis(self) -> bool:
        port = self.server.server_address[1]
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def do_GET(self):
        if not self.hote_permis():
            return self.repondre(403, {"erreur": "hôte refusé"})
        url = urlparse(self.path)
        if url.path == "/etat":
            q = parse_qs(url.query)
            en_cours = self.salle.en_cours()  # lu avant le journal : la page ne rate pas les dernières lignes
            id_, depuis = q.get("id", [en_cours or ""])[0], q.get("depuis", ["0"])[0]
            if id_ and not ID.fullmatch(id_) or not depuis.isdigit():
                return self.repondre(400, {"erreur": "demande invalide"})
            return self.repondre(200, {"en_cours": en_cours, "evenements": evenements(id_, int(depuis)) if id_ else []})
        if url.path == "/passees":
            return self.repondre(200, passees())
        if url.path == "/reglages":
            try:
                return self.repondre(200, reglages.choix())
            except ValueError as e:
                return self.repondre(400, {"erreur": str(e)})
        if not (f := fichiers().get(url.path)):
            return self.repondre(404, {"erreur": "introuvable"})
        corps = f.read_bytes()
        if f.name == "index.html":
            corps = corps.replace(b"__JETON__", self.jeton.encode()).replace(b'lang="fr"', f'lang="{textes.langue_choisie(relire=True)}"'.encode())
        self.repondre(200, corps, TYPES[f.suffix])

    def do_POST(self):
        self.close_connection = True
        if not self.hote_permis() or self.headers.get("Origin") != f"http://{self.headers.get('Host')}" \
                or not secrets.compare_digest(self.headers.get("X-Jeton", "").encode(), self.jeton.encode()):
            return self.repondre(403, {"erreur": textes.dire("demande_refusee")})
        try:
            taille = int(self.headers.get("Content-Length", 0))
            if not 0 <= taille <= 10_000:
                raise ValueError("demande trop longue")
            d = json.loads(self.rfile.read(taille) or b"{}")
            if self.path == "/lancer":
                return self.repondre(200, {"id": self.salle.lancer(str(d.get("question", "")), d.get("montant"))})
            if self.path == "/reglages":
                self.salle.regler(d)
                return self.repondre(200, {"ok": True})
            if self.path == "/arreter":
                self.salle.arreter()
                return self.repondre(200, {"ok": True})
        except (ValueError, AttributeError, RuntimeError, OSError) as e:
            return self.repondre(400, {"erreur": str(e)})
        self.repondre(404, {"erreur": "introuvable"})


class Serveur(ThreadingHTTPServer):
    allow_reuse_address = False  # sous Windows, True laisserait deux serveurs sur le même port
    daemon_threads = True


def main() -> int:
    url = f"http://127.0.0.1:{PORT}/"
    try:
        s = Serveur(("127.0.0.1", PORT), Page)
    except OSError:
        with urllib.request.urlopen(url, timeout=5) as r:
            if MARQUE not in r.read().decode("utf-8", "replace"):
                print(f"Le port {PORT} est pris par un autre programme.")
                return 1
        webbrowser.open(url)  # déjà ouverte : on y retourne
        return 0
    atexit.register(Page.salle.arreter)
    if "--sans-navigateur" not in sys.argv:
        webbrowser.open(url)
    print(f"Salle de réunion : {url}\nLaisse cette fenêtre ouverte. Ferme-la pour tout arrêter.")
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
