"""Écriture en ajout seul (evenements.jsonl) et lecture des événements et réunions passées.

Appelé par backend.reunion pour noter la réunion et par backend.serveur pour la diffuser à frontend/app.js.
Ne décide d'aucun état : il porte le contrat d'événements entre back-end et front-end
(debut, travaille, repos, panne, parole, sujet, absent, entreprise, avis, vote, verdict, fin)."""

from __future__ import annotations

import json
from pathlib import Path
import threading
import time

from backend import textes
from backend.chemins import REUNIONS


class Journal:
    """Une ligne JSON par événement, numérotée, jamais réécrite."""

    def __init__(self, dossier: Path):
        self.chemin, self.verrou = dossier / "evenements.jsonl", threading.Lock()
        self.n = len(self.chemin.read_text(encoding="utf-8").splitlines()) if self.chemin.exists() else 0

    def __call__(self, type_: str, acteur: str | None = None, texte: str = "", **plus) -> None:
        with self.verrou, self.chemin.open("a", encoding="utf-8") as f:
            self.n += 1
            f.write(json.dumps({"n": self.n, "t": round(time.time(), 2), "type": type_, "acteur": acteur,
                                "texte": texte, **plus}, ensure_ascii=False) + "\n")

    def dire(self, type_: str, acteur: str | None, code: str, **params) -> None:
        """Une phrase fixe : la page l'affiche dans sa langue grâce au code, `texte` reste lisible seul."""
        self(type_, acteur, textes.dire(code, **params), code=code, params=params)


def evenements(id_: str, depuis: int) -> list[dict]:
    chemin = REUNIONS / id_ / "evenements.jsonl"
    if not chemin.exists():
        return []
    # La dernière ligne peut être en cours d'écriture : elle viendra au prochain appel.
    lignes = chemin.read_text(encoding="utf-8", errors="replace").split("\n")[:-1]
    return [json.loads(x) for x in lignes[depuis:]]


def passees() -> list[dict]:
    r = []
    for d in sorted(REUNIONS.glob("*/verdict.json"), reverse=True)[:30]:
        v = json.loads(d.read_text(encoding="utf-8"))
        r.append({"id": d.parent.name, "nom": v["nom"], "verdict": v["verdict"]})
    return r
