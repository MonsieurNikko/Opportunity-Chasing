"""Écriture en ajout seul (evenements.jsonl) et lecture des événements et réunions passées.

Appelé par backend.reunion pour noter la réunion et par backend.serveur pour la diffuser à frontend/app.js.
Ne décide d'aucun état : il porte le contrat d'événements entre back-end et front-end
(debut, travaille, repos, panne, parole, appel, radar, sujet, absent, entreprise, avis, vote, verdict, reponse, fin)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import threading
import time

from backend import textes
from backend.chemins import REUNIONS


class Journal:
    """Une ligne JSON par événement, numérotée, jamais réécrite."""

    def __init__(self, dossier: Path):
        self.chemin, self.verrou = dossier / "evenements.jsonl", threading.Lock()
        contenu = self.chemin.read_bytes() if self.chemin.exists() else b""
        if contenu and not contenu.endswith(b"\n"):  # programme arrêté au milieu d'une ligne
            contenu += b"\n"
            with self.chemin.open("ab") as f:
                f.write(b"\n")
        self.n = contenu.count(b"\n")

    def __call__(self, type_: str, acteur: str | None = None, texte: str = "", **plus) -> None:
        with self.verrou, self.chemin.open("a", encoding="utf-8") as f:
            self.n += 1
            f.write(json.dumps({"n": self.n, "t": round(time.time(), 2), "type": type_, "acteur": acteur,
                                "texte": texte, **plus}, ensure_ascii=False) + "\n")

    def dire(self, type_: str, acteur: str | None, code: str, **params) -> None:
        """Une phrase fixe : la page l'affiche dans sa langue grâce au code, `texte` reste lisible seul."""
        self(type_, acteur, textes.dire(code, **params), code=code, params=params)


def lire(texte: str) -> dict | None:
    try:
        d = json.loads(texte)
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def ecrire(chemin: Path, texte: str) -> None:
    """Le fichier apparaît complet ou pas du tout."""
    tmp = chemin.with_suffix(".tmp")
    tmp.write_text(texte, encoding="utf-8")
    os.replace(tmp, chemin)


def evenements(id_: str, depuis: int) -> list[dict]:
    chemin = REUNIONS / id_ / "evenements.jsonl"
    if not chemin.exists():
        return []
    # La dernière ligne peut être en cours d'écriture : elle viendra au prochain appel.
    lignes = chemin.read_text(encoding="utf-8", errors="replace").split("\n")[:-1]
    # La page compte les événements reçus : écarter les lignes abîmées avant de couper.
    return [e for e in map(lire, lignes) if e][depuis:]


def passees() -> list[dict]:
    r = []
    fichiers = [*REUNIONS.glob("*/verdict.json"), *REUNIONS.glob("*/reponse.json")]
    for d in sorted(fichiers, key=lambda f: f.parent.name, reverse=True):
        if d.parent.name.startswith("."):
            continue
        v = lire(d.read_text(encoding="utf-8", errors="replace"))
        cle = "verdict" if d.stem == "verdict" else "genre"
        if v and "nom" in v and cle in v:
            r.append({"id": d.parent.name, "nom": v["nom"], cle: v[cle]})
        if len(r) == 30:
            break
    return r
