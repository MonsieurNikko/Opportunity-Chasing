"""Génère le scénario fictif frontend/demo.jsonl (et sa traduction demo.en.jsonl) en appliquant les vraies règles de vote.

Appelé en ligne de commande (`python tests/generer_demo.py`) quand le format du journal évolue.
Ne lance aucune réunion réelle et n'interroge aucune IA."""

from __future__ import annotations

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import textes
from backend.chemins import FRONTEND
from backend.regles import VOTANTS, conclure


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


# Les textes inventés de la démo, traduits. Les phrases fixes viennent des fichiers de langue.
ANGLAIS = {
    "On achète Novaquell, mais tout petit : 110 €. C'est un pari, pas un placement tranquille.":
        "We buy Novaquell, but very small: €110. It's a bet, not a quiet investment.",
    "Vote des équipes : 3 oui, 0 non": "Team vote: 3 yes, 0 no",
    "Une petite entreprise qui prépare un vaccin. Dans trois semaines, on saura si son vaccin marche.":
        "A small company working on a vaccine. In three weeks, we will know if its vaccine works.",
    "Site de l'entreprise (exemple inventé)": "Company website (made-up example)",
    "Peu de gens en parlent encore. Si le vaccin marche, beaucoup voudront acheter, et le prix peut monter.":
        "Few people are talking about it yet. If the vaccine works, many will want in, and the price can rise.",
    "Registre des essais cliniques (exemple inventé)": "Clinical trials registry (made-up example)",
    "Alpha : trois fois plus d'échanges que d'habitude": "Alpha: three times more trading than usual",
    "Si le vaccin ne marche pas, le prix peut perdre plus de la moitié en une nuit. Personne ne connaît le résultat d'avance.":
        "If the vaccine fails, the price can lose more than half overnight. Nobody knows the result in advance.",
    "Veto, d'après des essais ratés comparables (exemple inventé)": "Veto, based on similar failed trials (made-up example)",
    "110 € d'achat et 2 € de frais. Fais comme si ces 112 € étaient déjà perdus. Si ça te gêne, n'achète pas.":
        "€110 to buy and €2 in fees. Act as if that €112 is already lost. If that bothers you, don't buy.",
    "Calcul de Vault, frais compris": "Vault's figures, fees included",
    "Prix de vente calculé par Vault": "Selling price worked out by Vault",
    "Tu achètes pour 110 €. Si le prix descend à 10,10 €, tu vends. Si l'essai est repoussé, tu vends aussi.":
        "You buy €110 worth. If the price drops to €10.10, you sell. If the trial is delayed, you sell too.",
    "J'ai 150 €, je tente quoi ?": "I have €150, what should I try?",
    "Trois fois plus d'échanges que d'habitude, et le prix n'a presque pas bougé.":
        "Three times more trading than usual, and the price has barely moved.",
    "Le résultat de son essai de vaccin tombe dans trois semaines. Peu d'articles en parlent.":
        "Its vaccine trial result is due in three weeks. Few articles mention it.",
    "Si l'essai rate, le titre peut perdre 60 % en une nuit.": "If the trial fails, the stock can lose 60% overnight.",
    "Le volume confirme l'intérêt.": "Trading volume confirms the interest.",
    "La date est connue et encore peu commentée.": "The date is known and still little discussed.",
    "D'accord, avec une petite mise que tu peux perdre en entier.": "Agreed, with a small stake you can afford to lose entirely.",
    "Un résultat daté, encore peu commenté, avec une petite mise.": "A dated result, still little discussed, with a small stake.",
    "Résultat d'essai, dans trois semaines": "Trial result, in three weeks",
    "L'essai est repoussé.": "The trial is delayed.",
}


def generer(langue: str = "fr") -> list[dict]:
    textes.langue_choisie = lambda relire=False: langue  # la démo ne suit pas reglages.toml
    textes.reglage = {"langue": langue, "devise": "EUR", "courtier": ""}.__getitem__
    traduit = (lambda x: x) if langue == "fr" else ANGLAIS.__getitem__
    lignes: list[dict] = []
    t = 0.0

    def e(delai: float, type_: str, acteur: str | None = None, texte: str = "", deja: str = "", **plus) -> None:
        nonlocal t
        t += delai
        if "code" not in plus and type_ not in ("sujet", "entreprise") and texte:
            texte = traduit(texte)
        texte = deja or texte
        lignes.append({"n": len(lignes) + 1, "t": round(t, 2), "type": type_, "acteur": acteur, "texte": texte, **plus})

    def fixe(delai: float, type_: str, acteur: str | None, code: str, **params) -> None:
        e(delai, type_, acteur, textes.dire(code, **params), code=code, params=params)

    e(0, "debut", None, "J'ai 150 €, je tente quoi ?", demo=True, montant=150, devise="EUR")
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
    for v in votes.values():
        if v:
            v["phrase"] = traduit(v["phrase"])
    for acteur in VOTANTS:
        e(1.4, "repos", acteur)
        e(0.1, "vote", acteur, deja=votes[acteur]["phrase"], vote=votes[acteur]["vote"], cible={"quant": "controle", "veille": "controle", "controle": "veille"}[acteur])
    e(
        0.8, "verdict", "decideur", "Un résultat daté, encore peu commenté, avec une petite mise.",
        verdict=conclure(votes), nom="Novaquell", ticker="NVQL", prix=12.4, devise="EUR",
        mise_eur=110, perte_max_eur=112, montant_donne=True, stop_prix=10.1, votes=votes,
        risque=traduit("Si l'essai rate, le titre peut perdre 60 % en une nuit."),
        evenement=traduit("Résultat d'essai, dans trois semaines"), sortie=traduit("L'essai est repoussé."), liens=[],
        explication=[{"cle": cle, "texte": traduit(texte), "sources": [{"titre": traduit(s)} for s in sources]} for cle, texte, sources in EXPLICATION],
    )
    e(0.5, "fin")
    return lignes


def main() -> None:
    for langue, fichier in (("fr", "demo.jsonl"), ("en", "demo.en.jsonl")):
        contenu = "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in generer(langue))
        (FRONTEND / fichier).write_bytes(contenu.encode("utf-8"))


if __name__ == "__main__":
    main()
