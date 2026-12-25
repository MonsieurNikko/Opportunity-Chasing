"""Adaptateur Claude Code en sous-processus isolé, sans accès aux fichiers du PC.

Appelé par backend.ia. Seule IA permise pour l'équipe Recherche, avec la recherche web.
Ne choisit pas quand prendre le relais et n'écrit aucun fichier."""

from __future__ import annotations

import json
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


def lire_recherche(sortie, sources):
    """Références permises à Radar : les liens rendus par WebSearch et les pages ouvertes avec succès par WebFetch."""
    resultat = None
    recherches, ouvertes = set(), {}
    for ligne in sortie.splitlines():
        if not ligne.strip():
            continue
        message = json.loads(ligne)
        if message.get("type") == "result":
            resultat = ligne
        for bloc in message.get("message", {}).get("content", []):
            if not isinstance(bloc, dict):
                continue
            if (message.get("type") == "assistant" and bloc.get("type") == "tool_use"
                    and bloc.get("name") == "WebSearch" and bloc.get("id")):
                recherches.add(bloc["id"])
            if message.get("type") == "assistant" and bloc.get("type") == "tool_use" and bloc.get("name") == "WebFetch" and bloc.get("id"):
                ouvertes[bloc.get("id")] = (bloc.get("input") or {}).get("url")
            if (message.get("type") == "user" and bloc.get("type") == "tool_result" and not bloc.get("is_error")
                    and isinstance(ouvertes.get(bloc.get("tool_use_id")), str)
                    and bloc.get("content") and "REDIRECT DETECTED" not in str(bloc["content"])[:300]):
                sources.add(ouvertes[bloc["tool_use_id"]])
            if (message.get("type") != "user" or bloc.get("type") != "tool_result"
                    or bloc.get("tool_use_id") not in recherches or bloc.get("is_error")):
                continue
            texte = bloc.get("content")
            if isinstance(texte, str) and texte.startswith("Web search results for query:"):
                for ligne_liens in texte.splitlines():
                    if not ligne_liens.startswith("Links: ["):
                        continue
                    try:
                        liens = json.loads(ligne_liens.removeprefix("Links: "))
                    except json.JSONDecodeError:
                        continue
                    for lien in liens:
                        if isinstance(lien, dict) and isinstance(lien.get("url"), str):
                            sources.add(lien["url"])
    if not resultat:
        raise RuntimeError("Résultat de recherche absent")
    return resultat


def repondre(prompt: str, *, usage: dict | None = None, outils: str = "", agent: str = "", modele: str = "",
             delai: int = 420, sources: set[str] | None = None, effort: str = "",
             session: str = "", reprendre: bool = False) -> str:
    """Claude sans accès au PC : au plus la recherche web. La consigne passe par l'entrée standard.

    `session` (UUID) garde la conversation sur ce PC ; `reprendre` la rouvre. Sans session, rien n'est gardé."""
    cmd = [shutil.which("claude") or "claude", "-p", "--model", modele or "sonnet", "--tools", outils, "--strict-mcp-config",
           "--setting-sources", "", *(["--resume" if reprendre else "--session-id", session] if session else ["--no-session-persistence"]),
           "--output-format", "json"]
    if sources is not None:
        cmd[-1] = "stream-json"
        cmd += ["--verbose", "--max-turns", "10"]
    cmd += ["--effort", effort or ("xhigh" if delai > 120 else "medium")]
    if outils:
        cmd += ["--allowedTools", outils]
    try:
        sortie = executer(cmd, prompt, delai=delai)
    except EchecCommande as e:
        relever(e.sortie, usage)
        raise
    if sources is not None:
        sortie = lire_recherche(sortie, sources)
    relever(sortie, usage)
    d = extraire_json(sortie, "result")
    if d.get("is_error"):
        raise RuntimeError(str(d["result"])[:200])
    return d["result"]
