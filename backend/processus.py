"""Lancement et arrêt des sous-processus (outils Python et CLI d'IA) depuis la racine du dépôt.

Appelé par backend.reunion, backend.serveur et les adaptateurs de backend.ia.
Ne choisit ni quelle IA interroger ni comment interpréter les réponses métier."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

from backend.chemins import PREVISION, RACINE
from backend.reglages import actuels
from backend.regles import extraire_json

WINDOWS = os.name == "nt"


def tuer(pid: int) -> None:
    """Arrête un programme lancé ici, et ceux qu'il a lancés."""
    if WINDOWS:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)
    else:
        os.kill(pid, 9)


def executer(cmd: list[str], entree: str = "", *, delai: int, outil: bool = False) -> str:
    # Une IA lancée depuis une session Claude ne doit pas se croire dans cette session.
    env = {k: v for k, v in os.environ.items()
           if k != "CLAUDECODE" and (not k.startswith("CLAUDE_CODE_") or k == "CLAUDE_CODE_OAUTH_TOKEN")}
    env["PYTHONUTF8"] = "1"
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=RACINE, env=env,
                         text=True, encoding="utf-8", errors="replace",
                         creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0)
    try:
        sortie, erreurs = p.communicate(entree, timeout=delai)
    except subprocess.TimeoutExpired:
        tuer(p.pid)
        p.communicate()
        raise RuntimeError(f"pas de réponse après {delai} s") from None
    if p.returncode == 75:
        raise RuntimeError("quota épuisé")
    if p.returncode:
        if outil and p.returncode == 1 and sortie.strip():
            verifier_outil(sortie)
        try:  # Claude écrit la cause de sa panne dans sa réponse
            raison = str(extraire_json(sortie, "result")["result"])[:200]
        except RuntimeError:
            raison = ""
        raise RuntimeError(raison or (erreurs.strip().splitlines() or [f"code {p.returncode}"])[-1][:200])
    return sortie


def verifier_outil(sortie: str) -> dict:
    d = extraire_json(sortie, "ok")
    if not d["ok"]:
        raise RuntimeError(str(d.get("erreur", "échec"))[:200])
    return d


def script(nom: str, *args: str) -> dict:
    outil = nom.removesuffix(".py")
    if outil == "prevision":
        cmd = [shutil.which("uv") or "uv", "run", "--script", str(PREVISION), *args]
    else:
        cmd = [sys.executable, "-m", f"backend.outils.{outil}", *args]
    return verifier_outil(executer(cmd, delai=actuels().delai_outils, outil=True))
