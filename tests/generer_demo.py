"""Génère le scénario fictif frontend/demo.jsonl en appliquant les vraies règles de vote.

Appelé en ligne de commande (`python tests/generer_demo.py`) quand le format du journal évolue.
Ne lance aucune réunion réelle et n'interroge aucune IA."""

from __future__ import annotations

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.chemins import FRONTEND
from backend.regles import VOTANTS, conclure
from backend.textes import dire


EXPLICATION = [
    ("decision", "On achète Novaquell, mais tout petit : 110 €. C'est un pari, pas un placement tranquille.",
     ["Vote des équipes : 3 oui, 0 non"]),
    ("entreprise", "Une petite entreprise qui prépare un vaccin. Dans trois semaines, on saura si son vaccin marche.",
     ["Site de l'entreprise (exemple inventé)"]),
    ("pourquoi", "Peu de gens en parlent encore. Si le vaccin marche, beaucoup voudront acheter, et le prix peut monter.",
     ["Registre des essais cliniques (exemple inventé)", "Alpha : trois fois plus d'échanges que d'habitude"]),
    ("risque", "Si le vaccin ne marche pas, le prix peut perdre plus de la moitié en une nuit. Personne ne connaît le résultat d'avance.",
     ["Veto, d'après des essais ratés comparables (exemple inventé)"]),
    ("argent", "110 € d'achat et 2 € de frais. Fais comme si ces 112 € étaient déjà perdus. Si ça te gêne, n'achète pas.",
     ["Calcul de Vault, frais compris"]),
    ("agir", "Tu achètes pour 110 €. Si le prix descend à 10,10 €, tu vends. Si l'essai est repoussé, tu vends aussi.",
     ["Prix de vente calculé par Vault"]),
]


def generer() -> list[dict]:
    lignes: list[dict] = []
    t = 0.0

    def e(delai: float, type_: str, acteur: str | None = None, texte: str = "", **plus) -> None:
        nonlocal t
        t += delai
        lignes.append({"n": len(lignes) + 1, "t": round(t, 2), "type": type_, "acteur": acteur, "texte": texte, **plus})

    def fixe(delai: float, type_: str, acteur: str | None, code: str, **params) -> None:
        e(delai, type_, acteur, dire(code, **params), code=code, params=params)

    e(0, "debut", None, "J'ai 150 €, je tente quoi ?", demo=True, montant=150)
    fixe(0.3, "travaille", "decideur", "lit_question")
    e(1.6, "repos", "decideur")
    e(0.1, "sujet", "decideur", "NVQL", ticker="NVQL", montant=150)
    for acteur, code in (
        ("quant", "lit_prix"),
        ("trading", "calcule_mise"),
        ("veille", "lit_news"),
        ("controle", "verifie_tresorerie"),
    ):
        fixe(0.35, "travaille", acteur, code)
    fixe(0.3, "absent", "prevision", "modeles_non_valides")
    e(2.2, "repos", "quant")
    e(
        0.2, "entreprise", "quant", "Novaquell",
        ticker="NVQL", prix=12.4, devise="EUR",
        courbe=[11.9, 12.6, 12.2, 11.4, 11.7, 10.9, 10.6, 11.1, 10.8, 10.2, 10.5, 10.4, 10.9, 10.7, 11.2, 11.0, 11.6, 11.5, 12.1, 11.8, 12.4],
    )
    e(0.8, "repos", "trading")
    e(0.5, "repos", "controle")
    e(0.6, "repos", "veille")
    fixe(0.2, "parole", "trading", "mise_calculee", mise="110", perte="112")
    fixe(0.2, "travaille", "quant", "etudie_graphique")
    fixe(0.2, "travaille", "veille", "cherche_web")
    e(2.4, "repos", "quant")
    e(0.1, "avis", "quant", "Trois fois plus d'échanges que d'habitude, et le prix n'a presque pas bougé.", position="acheter", confiance=64)
    e(1.2, "repos", "veille")
    e(0.1, "avis", "veille", "Le résultat de son essai de vaccin tombe dans trois semaines. Peu d'articles en parlent.", position="acheter", confiance=61)
    fixe(0.2, "travaille", "controle", "cherche_faille")
    e(2.6, "repos", "controle")
    e(0.1, "avis", "controle", "Si l'essai rate, le titre peut perdre 60 % en une nuit.", position="attendre", confiance=55)
    for acteur in VOTANTS:
        fixe(0.25, "travaille", acteur, "debat")
    votes = {
        "quant": {"vote": "oui", "phrase": "Le volume confirme l'intérêt.", "defaut_grave": False},
        "veille": {"vote": "oui", "phrase": "La date est connue et encore peu commentée.", "defaut_grave": False},
        "controle": {"vote": "oui", "phrase": "D'accord, avec une petite mise que tu peux perdre en entier.", "defaut_grave": False},
        "prevision": None,
    }
    for acteur in VOTANTS:
        e(1.4, "repos", acteur)
        e(0.1, "vote", acteur, votes[acteur]["phrase"], vote=votes[acteur]["vote"], cible={"quant": "controle", "veille": "controle", "controle": "veille"}[acteur])
    e(
        0.8, "verdict", "decideur", "Un résultat daté, encore peu commenté, avec une petite mise.",
        verdict=conclure(votes), nom="Novaquell", ticker="NVQL", prix=12.4, devise="EUR",
        mise_eur=110, perte_max_eur=112, montant_donne=True, stop_prix=10.1, votes=votes,
        risque="Si l'essai rate, le titre peut perdre 60 % en une nuit.",
        evenement="Résultat d'essai, dans trois semaines", sortie="L'essai est repoussé.", liens=[],
        explication=[{"cle": cle, "texte": texte, "sources": [{"titre": s} for s in sources]} for cle, texte, sources in EXPLICATION],
    )
    e(0.5, "fin")
    return lignes


def main() -> None:
    contenu = "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in generer())
    (FRONTEND / "demo.jsonl").write_text(contenu, encoding="utf-8")


if __name__ == "__main__":
    main()
