"""Salle de réunion : page locale qui lance une réunion et la montre en direct.

`uv run serveur.py` ouvre http://127.0.0.1:8765. La page démarre des programmes sur ce PC : elle n'écoute
que ce PC, refuse les autres sites (Host, Origin) et exige un jeton pour lancer ou arrêter.
"""

from __future__ import annotations

import atexit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
import subprocess
import sys
import threading
from urllib.parse import parse_qs, urlparse
import urllib.request
import webbrowser

import reunion

PORT = 8765
INTERFACE = Path(__file__).resolve().parent / "interface"
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".woff2": "font/woff2", ".jsonl": "application/x-ndjson; charset=utf-8", ".svg": "image/svg+xml"}
FICHIERS = {"/" + f.relative_to(INTERFACE).as_posix(): f for f in INTERFACE.rglob("*") if f.suffix in TYPES}
FICHIERS["/"] = INTERFACE / "index.html"
ID = re.compile(r"\d{8}-\d{6}")


class Salle:
    """Une seule réunion à la fois."""

    def __init__(self):
        self.verrou, self.processus, self.id = threading.Lock(), None, None

    def en_cours(self) -> str | None:
        return self.id if self.processus and self.processus.poll() is None else None

    def lancer(self, question, montant) -> str:
        with self.verrou:
            if self.en_cours():
                raise RuntimeError("Une réunion est déjà en cours.")
            id_ = reunion.creer(question, montant)
            with (reunion.REUNIONS / id_ / "erreurs.txt").open("w", encoding="utf-8") as erreurs:
                self.processus = subprocess.Popen(
                    [sys.executable, "-X", "utf8", "reunion.py", "lancer", id_], cwd=reunion.RACINE, stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL, stderr=erreurs, creationflags=subprocess.CREATE_NO_WINDOW if reunion.WINDOWS else 0)
            self.id = id_
            return id_

    def arreter(self) -> None:
        with self.verrou:
            if id_ := self.en_cours():
                reunion.tuer(self.processus.pid)
                self.processus.wait(10)
                reunion.Journal(reunion.REUNIONS / id_)("fin", None, "Réunion arrêtée.")


def evenements(id_: str, depuis: int) -> list[dict]:
    chemin = reunion.REUNIONS / id_ / "evenements.jsonl"
    if not chemin.exists():
        return []
    # La dernière ligne peut être en cours d'écriture : elle viendra au prochain appel.
    lignes = chemin.read_text(encoding="utf-8", errors="replace").split("\n")[:-1]
    return [json.loads(x) for x in lignes[depuis:]]


def passees() -> list[dict]:
    r = []
    for d in sorted(reunion.REUNIONS.glob("*/verdict.json"), reverse=True)[:30]:
        v = json.loads(d.read_text(encoding="utf-8"))
        r.append({"id": d.parent.name, "nom": v["nom"], "verdict": v["verdict"]})
    return r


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
        if not (f := FICHIERS.get(url.path)):
            return self.repondre(404, {"erreur": "introuvable"})
        corps = f.read_bytes()
        if f.name == "index.html":
            corps = corps.replace(b"__JETON__", self.jeton.encode())
        self.repondre(200, corps, TYPES[f.suffix])

    def do_POST(self):
        self.close_connection = True
        if not self.hote_permis() or self.headers.get("Origin") != f"http://{self.headers.get('Host')}" \
                or not secrets.compare_digest(self.headers.get("X-Jeton", "").encode(), self.jeton.encode()):
            return self.repondre(403, {"erreur": "Demande refusée. Recharge la page."})
        try:
            taille = int(self.headers.get("Content-Length", 0))
            if not 0 <= taille <= 10_000:
                raise ValueError("demande trop longue")
            d = json.loads(self.rfile.read(taille) or b"{}")
            if self.path == "/lancer":
                return self.repondre(200, {"id": self.salle.lancer(str(d.get("question", "")), d.get("montant"))})
            if self.path == "/arreter":
                self.salle.arreter()
                return self.repondre(200, {"ok": True})
        except (ValueError, AttributeError, RuntimeError) as e:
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
            if "Opportunity Chasing" not in r.read().decode("utf-8", "replace"):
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
