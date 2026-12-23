"""Règles pures de lecture des réponses JSON des IA et de calcul du verdict de réunion.

Appelé par backend.reunion, backend.processus, backend.ia et les tests.
Ne fait aucune entrée-sortie, aucun appel réseau et ne lit aucun fichier."""

from __future__ import annotations

import json

VOTANTS = ("quant", "veille", "controle")


def extraire_json(texte: str, cle: str) -> dict:
    """Dernier objet JSON du texte qui contient la clé attendue."""
    trouve, i, lecteur = None, 0, json.JSONDecoder()
    while (i := texte.find("{", i)) >= 0:
        try:
            d, fin = lecteur.raw_decode(texte, i)
        except json.JSONDecodeError:
            i += 1
            continue
        if isinstance(d, dict) and cle in d:
            trouve = d
        i = fin
    if trouve is None:
        raise RuntimeError("réponse illisible")
    return trouve


def lire_avis(texte: str) -> dict:
    d = extraire_json(texte, "position")
    confiance = d.get("confiance")
    if d["position"] not in ("acheter", "attendre", "eviter") or type(d.get("defaut_grave")) is not bool \
            or type(confiance) not in (int, float) or not 0 <= confiance <= 100:
        raise RuntimeError("avis mal formé")
    liens = [{"titre": str(x.get("titre", ""))[:120], "url": x["url"]} for x in d.get("liens") or []
             if isinstance(x, dict) and str(x.get("url", "")).startswith("https://")]
    return {"position": d["position"], "confiance": round(confiance), "phrase": str(d.get("phrase", ""))[:220],
            "arguments": [str(a)[:400] for a in (d.get("arguments") or [])[:5]], "change_avis": str(d.get("change_avis", ""))[:400],
            "evenement": str(d.get("evenement") or "")[:200], "defaut_grave": d["defaut_grave"], "liens": liens[:6]}


def lire_vote(texte: str) -> dict:
    d = extraire_json(texte, "vote")
    if d["vote"] not in ("oui", "non") or type(d.get("defaut_grave")) is not bool:
        raise RuntimeError("vote mal formé")
    return {"vote": d["vote"], "phrase": str(d.get("phrase", ""))[:220], "defaut_grave": d["defaut_grave"]}


def conclure(votes: dict[str, dict | None], perime: bool = False) -> str:
    """Un vote absent (None) bloque toujours l'achat."""
    v = {r: votes.get(r) for r in (*VOTANTS, "prevision")}
    grave = {r for r, x in v.items() if x and x["vote"] == "non" and x.get("defaut_grave")}
    if "controle" in grave and len(grave) >= 2:
        return "eviter"
    if not perime and all(v[r] and v[r]["vote"] == "oui" for r in VOTANTS) and not (v["prevision"] and v["prevision"]["vote"] == "non"):
        return "acheter"
    return "attendre"


def vote_prevision(d: dict) -> dict | None:
    """Oui à 55 % et plus, non à 45 % et moins. Modèles en désaccord : abstention."""
    sens = set()
    for m in d["modeles"].values():
        if m["peut_voter"]:
            p = m["probabilite_hausse_pct"]
            sens.add("oui" if p >= 55 else "non" if p <= 45 else None)
    return {"vote": sens.pop(), "phrase": "Le modèle suit sa probabilité de hausse.", "defaut_grave": False} \
        if len(sens) == 1 and None not in sens else None
