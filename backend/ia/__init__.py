"""Choisit l'IA de chaque équipe selon reglages.toml et passe au relais en cas de panne ou de réponse illisible.

Appelé par backend.reunion via demander (avis et votes) et petite_tache (lecture de la question et chasse).
Ne construit aucun prompt métier et ne calcule aucun verdict."""

from __future__ import annotations

from pathlib import Path
import sys

from backend import reglages
from backend.ia import agent_run, claude, qwen
from backend.regles import extraire_json, lire_avis, lire_vote

# Un module par IA, tous avec la même fonction `repondre`.
ADAPTATEURS = {"qwen": qwen, "claude": claude, "antigravity": agent_run, "copilot": agent_run}


def interroger(role: str, prompt: str, verifier, *, consigne: Path | None = None, outils: str = "") -> str:
    equipe, erreur = reglages.actuels().equipes[role], None
    for nom, modele in equipe.ias:
        try:
            r = ADAPTATEURS[nom].repondre(prompt, agent=nom, modele=modele, delai=equipe.delai, consigne=consigne, outils=outils)
            verifier(r)
            return r
        except Exception as e:
            erreur = e
            print(f"{role} : {nom} n'a pas répondu correctement : {e}", file=sys.stderr)
    raise erreur


def petite_tache(prompt: str, cle: str = "ticker") -> str:
    return interroger("decideur", prompt, lambda r: extraire_json(r, cle))


def demander(role: str, prompt: str, dossier: Path, etape: str) -> str:
    consigne = dossier / f"{etape}_{role}.md"
    consigne.write_text(prompt, encoding="utf-8")
    return interroger(role, prompt, lire_avis if etape == "avis" else lire_vote, consigne=consigne,
                      outils="WebSearch,WebFetch" if role == "veille" and etape == "avis" else "")
