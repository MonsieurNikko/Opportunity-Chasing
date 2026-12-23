"""Adaptateur Claude Code en sous-processus isolé, sans accès aux fichiers du PC.

Appelé par backend.ia. Seule IA permise pour l'équipe Recherche, avec la recherche web.
Ne choisit pas quand prendre le relais et n'écrit aucun fichier."""

from __future__ import annotations

from pathlib import Path
import shutil

from backend.processus import executer
from backend.regles import extraire_json


def repondre(prompt: str, *, consigne: Path | None = None, outils: str = "", agent: str = "", modele: str = "", delai: int = 420) -> str:
    """Claude sans accès au PC : au plus la recherche web. La consigne passe par l'entrée standard."""
    cmd = [shutil.which("claude") or "claude", "-p", "--model", modele or "sonnet", "--tools", outils, "--strict-mcp-config",
           "--setting-sources", "", "--no-session-persistence", "--output-format", "json"]
    if outils:
        cmd += ["--allowedTools", outils]
    d = extraire_json(executer(cmd, prompt, delai=delai), "result")
    if d.get("is_error"):
        raise RuntimeError(str(d["result"])[:200])
    return d["result"]
