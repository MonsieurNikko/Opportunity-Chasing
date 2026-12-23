"""Emplacements des dossiers et fichiers du projet calculés depuis la racine du dépôt.

Importé par le serveur, la réunion, le journal, les sous-processus et les outils (hors prevision.py, autonome).
Ne crée aucun dossier et ne lit aucun fichier."""

from __future__ import annotations

from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
DATA = RACINE / "data"
FRONTEND = RACINE / "frontend"
REGLAGES = RACINE / "reglages.toml"
REUNIONS = DATA / "reunions"
EVALUATION = DATA / "evaluation_modeles.json"
CARNET = DATA / "carnet.jsonl"
CACHE = DATA / "cache"
LISTE_TR = CACHE / "trade_republic.json"
# Cloné à part, jamais copié dans le dépôt (AGPL) : lu comme des données, jamais exécuté.
CATALOGUE = DATA / "worldmonitor" / "shared" / "news-catalog.server.generated.ts"
MONITEUR = DATA / "moniteur.html"
PREVISION = RACINE / "backend" / "outils" / "prevision.py"
