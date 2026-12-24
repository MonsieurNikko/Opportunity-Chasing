"""Phrases fixes du programme, lues dans frontend/langues/<langue>.json, le même fichier que la page.

Appelé par backend.journal, backend.reunion et backend.serveur.
Ne traduit pas ce que disent les IA."""

from __future__ import annotations

import functools
import json

from backend.chemins import FRONTEND
from backend.reglages import actuels

DEFAUT = "fr"
CONSIGNE_MONDE = ("Ne parle d'un événement de « monde » que si tu peux expliquer son lien direct avec "
                  "l'entreprise. Dans ce cas, explique ce lien.")


@functools.cache
def langue(code: str) -> dict:
    return json.loads((FRONTEND / "langues" / f"{code}.json").read_text(encoding="utf-8"))


def langue_choisie(relire: bool = False) -> str:
    """Le français si reglages.toml est invalide : l'erreur elle-même doit pouvoir s'afficher."""
    if relire:
        actuels.cache_clear()
    try:
        return actuels().langue
    except ValueError:
        return DEFAUT


def noms_equipes() -> dict:
    return {cle: equipe["nom"] for cle, equipe in langue(langue_choisie())["equipes"].items()}


def par_nom(avis: dict) -> dict:
    noms = noms_equipes()
    return {noms.get(cle, cle): valeur for cle, valeur in avis.items() if valeur}


def consigne_equipes() -> str:
    return "Pour désigner les équipes, utilise uniquement ces noms : " + ", ".join(noms_equipes().values()) + "."


def dire(code: str, **params) -> str:
    d = langue(langue_choisie())
    if "equipes" in params:  # des identifiants : on affiche les noms
        params["equipes"] = ", ".join(d["equipes"][e]["nom"] for e in params["equipes"])
    return d["journal"][code].format(**params)
