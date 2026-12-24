"""Adaptateur Claude Code en sous-processus isolé, sans accès aux fichiers du PC.

Appelé par backend.ia. Seule IA permise pour l'équipe Recherche, avec la recherche web.
Ne choisit pas quand prendre le relais et n'écrit aucun fichier."""

from __future__ import annotations

import shutil

from backend.processus import EchecCommande, executer
from backend.regles import extraire_json


def relever(sortie, usage):
    try:
        d = extraire_json(sortie, "usage")["usage"]
    except RuntimeError:
        return
    if usage is None or not isinstance(d, dict):
        return
    entrees = [d.get("input_tokens"), d.get("cache_creation_input_tokens", 0), d.get("cache_read_input_tokens", 0)]
    if all(type(n) is int and n >= 0 for n in entrees):
        usage["input_tokens"] = sum(entrees)
    usage["output_tokens"] = d.get("output_tokens")


def repondre(prompt: str, *, usage: dict | None = None, outils: str = "", agent: str = "", modele: str = "", delai: int = 420) -> str:
    """Claude sans accès au PC : au plus la recherche web. La consigne passe par l'entrée standard."""
    cmd = [shutil.which("claude") or "claude", "-p", "--model", modele or "sonnet", "--tools", outils, "--strict-mcp-config",
           "--setting-sources", "", "--no-session-persistence", "--output-format", "json"]
    # Le dernier mot du Boss doit tomber vite (90 s) ; tout le reste a le temps de réfléchir.
    cmd += ["--effort", "xhigh" if delai > 120 else "medium"]
    if outils:
        cmd += ["--allowedTools", outils]
    try:
        sortie = executer(cmd, prompt, delai=delai)
    except EchecCommande as e:
        relever(e.sortie, usage)
        raise
    relever(sortie, usage)
    d = extraire_json(sortie, "result")
    if d.get("is_error"):
        raise RuntimeError(str(d["result"])[:200])
    return d["result"]
