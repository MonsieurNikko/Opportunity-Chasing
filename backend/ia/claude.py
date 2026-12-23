"""Adaptateur Claude Code en sous-processus isolé, sans accès aux fichiers du PC.

Appelé par backend.ia pour l'équipe Recherche (avec recherche web) et en relais de Qwen sur les petites tâches.
Ne choisit pas quand prendre le relais et n'écrit aucun fichier."""

from __future__ import annotations

from pathlib import Path
import shutil

from backend.processus import DELAI_IA, executer
from backend.regles import extraire_json


def repondre(prompt: str, *, consigne: Path | None = None, outils: str = "", agent: str = "") -> str:
    """Claude sans accès au PC : au plus la recherche web. La consigne passe par l'entrée standard."""
    cmd = [shutil.which("claude") or "claude", "-p", "--model", "sonnet", "--tools", outils, "--strict-mcp-config",
           "--setting-sources", "", "--no-session-persistence", "--output-format", "json"]
    if outils:
        cmd += ["--allowedTools", outils]
    d = extraire_json(executer(cmd, prompt, DELAI_IA), "result")
    if d.get("is_error"):
        raise RuntimeError(str(d["result"])[:200])
    return d["result"]
