"""Choisit l'IA de chaque équipe selon reglages.toml et passe au relais en cas de panne ou de réponse illisible.

Appelé par backend.reunion via demander (avis et votes) et petite_tache (lecture de la question et chasse), et chercher (chasse, avec le web).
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


def interroger(role: str, prompt: str, verifier, *, etape: str, journal=None, outils: str = "", total: float | None = None) -> str:
    """`total` : secondes pour toutes les IA de l'équipe ensemble, sinon chacune a son délai."""
    equipe, erreur = reglages.actuels().equipes[role], TimeoutError("temps écoulé")
    fin = time.monotonic() + (total or 0)
    for nom, modele in equipe.ias:
        delai = equipe.delai if total is None else min(equipe.delai, int(fin - time.monotonic()))
        if delai <= 0:
            break
        debut, usage, ok = time.monotonic(), {}, False
        try:
            r = ADAPTATEURS[nom].repondre(prompt, agent=nom, modele=modele, delai=delai, usage=usage, outils=outils)
            verifier(r)
            ok = True
            return r
        except Exception as e:
            erreur = e
            print(f"{role} : {nom} n'a pas répondu correctement : {e}", file=sys.stderr)
        finally:
            if journal is not None:
                journal("appel", role, etape=etape, ia=usage.get("ia", f"{nom}/{modele}" if modele else nom),
                        ok=ok, duree=round(time.monotonic() - debut, 3),
                        entree=tokens(usage.get("input_tokens")), sortie=tokens(usage.get("output_tokens")))
    raise erreur


def tokens(n):
    return n if type(n) is int and n > 0 else None


def petite_tache(prompt: str, cle: str = "ticker", total: float | None = None, *, journal=None) -> str:
    return interroger("decideur", prompt, lambda r: extraire_json(r, cle), total=total,
                      etape="tri" if cle in ("ticker", "pistes") else "explication", journal=journal)


def chercher(role: str, prompt: str, cle: str, *, journal=None) -> str:
    """Prépare le choix d'une entreprise, avec la recherche web si l'IA de l'équipe la permet."""
    return interroger(role, prompt, lambda r: extraire_json(r, cle), etape="tri", journal=journal, outils="WebSearch,WebFetch")


def debattre(role: str, prompt: str, cle: str, permis: tuple[str, ...], *, journal=None) -> str:
    """Un tour de débat, sans le web. Une valeur hors de `permis` fait essayer le remplaçant."""
    def verifier(r: str) -> None:
        if extraire_json(r, cle)[cle] not in permis:
            raise RuntimeError(f"« {cle} » hors liste")
    return interroger(role, prompt, verifier, etape="debat", journal=journal)


def demander(role: str, prompt: str, dossier: Path, etape: str, *, journal=None) -> str:
    consigne = dossier / f"{etape}_{role}.md"
    consigne.write_text(prompt, encoding="utf-8")
    return interroger(role, prompt, lire_avis if etape == "avis" else lire_vote, etape=etape, journal=journal,
                      outils="WebSearch,WebFetch" if role == "veille" and etape == "avis" else "")
