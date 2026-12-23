"""Lancement et arrêt des sous-processus (outils Python et CLI d'IA) depuis la racine du dépôt.

Appelé par backend.reunion, backend.serveur et les adaptateurs de backend.ia.
Ne choisit ni quelle IA interroger ni comment interpréter les réponses métier."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

from backend.chemins import PREVISION, RACINE
from backend.regles import extraire_json

DELAI_SCRIPT, DELAI_IA = 180, 420
WINDOWS = os.name == "nt"


def tuer(pid: int) -> None:
    """Arrête un programme lancé ici, et ceux qu'il a lancés."""
    if WINDOWS:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)
    else:
        os.kill(pid, 9)


def executer(cmd: list[str], entree: str = "", delai: int = DELAI_SCRIPT) -> str:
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
        raise RuntimeError(f"pas de réponse après {delai // 60} min") from None
    if p.returncode == 75:
        raise RuntimeError("quota épuisé")
    if p.returncode and not sortie.strip():
        raise RuntimeError((erreurs.strip().splitlines() or [f"code {p.returncode}"])[-1][:200])
    return sortie


def script(nom: str, *args: str) -> dict:
    outil = nom.removesuffix(".py")
    if outil == "prevision":
        cmd = [shutil.which("uv") or "uv", "run", "--script", str(PREVISION), *args]
    else:
        cmd = [sys.executable, "-m", f"backend.outils.{outil}", *args]
    d = extraire_json(executer(cmd), "ok")
    if not d["ok"]:
        raise RuntimeError(str(d.get("erreur", "échec"))[:200])
    return d
