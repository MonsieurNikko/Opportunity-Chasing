"""Choisit l'IA de chaque équipe selon reglages.toml et passe au relais en cas de panne ou de réponse illisible.

Appelé par backend.reunion via demander (avis et votes) et petite_tache (lecture de la question et chasse).
Ne construit aucun prompt métier et ne calcule aucun verdict."""

from __future__ import annotations

from pathlib import Path
import sys
import time

from backend import reglages
from backend.ia import agent_run, claude, qwen
from backend.regles import extraire_json, lire_avis, lire_vote

# Un module par IA, tous avec la même fonction `repondre`.
ADAPTATEURS = {"qwen": qwen, "claude": claude, "antigravity": agent_run, "codex": agent_run, "copilot": agent_run}


def interroger(role: str, prompt: str, verifier, *, consigne: Path | None = None, outils: str = "", total: float | None = None) -> str:
    """`total` : secondes pour toutes les IA de l'équipe ensemble, sinon chacune a son délai."""
    equipe, erreur = reglages.actuels().equipes[role], TimeoutError("temps écoulé")
    fin = time.monotonic() + (total or 0)
    for nom, modele in equipe.ias:
        delai = equipe.delai if total is None else min(equipe.delai, int(fin - time.monotonic()))
        if delai <= 0:
            break
        try:
            r = ADAPTATEURS[nom].repondre(prompt, agent=nom, modele=modele, delai=delai, consigne=consigne, outils=outils)
            verifier(r)
            return r
        except Exception as e:
            erreur = e
            print(f"{role} : {nom} n'a pas répondu correctement : {e}", file=sys.stderr)
    raise erreur


def petite_tache(prompt: str, cle: str = "ticker", total: float | None = None) -> str:
    return interroger("decideur", prompt, lambda r: extraire_json(r, cle), total=total)


def demander(role: str, prompt: str, dossier: Path, etape: str) -> str:
    consigne = dossier / f"{etape}_{role}.md"
    consigne.write_text(prompt, encoding="utf-8")
    return interroger(role, prompt, lire_avis if etape == "avis" else lire_vote, consigne=consigne,
                      outils="WebSearch,WebFetch" if role == "veille" and etape == "avis" else "")
