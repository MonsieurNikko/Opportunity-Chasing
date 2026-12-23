"""Routage des appels aux IA par rôle d'équipe et bascule vers l'IA de relais en cas de panne.

Appelé par backend.reunion via demander (avis et votes) et petite_tache (lecture de la question et chasse).
Ne construit aucun prompt métier et ne calcule aucun verdict."""

from __future__ import annotations

from pathlib import Path
import sys

from backend.ia import agent_run, claude, qwen
from backend.regles import extraire_json, lire_avis, lire_vote


def petite_tache(prompt: str, cle: str = "ticker") -> str:
    """Tâche courte du décideur : Qwen d'abord, Claude s'il est éteint ou répond mal."""
    try:
        r = qwen.repondre(prompt)
        extraire_json(r, cle)
        return r
    except Exception as e:
        print(f"Qwen local indisponible, Claude prend le relais : {e}", file=sys.stderr)
        return claude.repondre(prompt)


def demander(role: str, prompt: str, dossier: Path, etape: str) -> str:
    consigne = dossier / f"{etape}_{role}.md"
    consigne.write_text(prompt, encoding="utf-8")
    if role == "veille":
        return claude.repondre(prompt, consigne=consigne, outils="WebSearch,WebFetch" if etape == "avis" else "")
    if role == "quant":
        try:
            r = qwen.repondre(prompt, consigne=consigne)
            (lire_avis if etape == "avis" else lire_vote)(r)
            return r
        except Exception as e:
            print(f"Qwen local indisponible, Antigravity prend le relais : {e}", file=sys.stderr)
    return agent_run.repondre(prompt, consigne=consigne, agent={"quant": "antigravity", "controle": "copilot"}[role])
