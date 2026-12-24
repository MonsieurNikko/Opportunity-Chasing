"""Tests hors ligne du tri des questions et des réponses sans vote.

Exécutés par pytest sur dossiers temporaires. Ne lance aucune vraie IA."""

import json
from pathlib import Path

import pytest

from backend import journal, regles, reunion, textes
from tests.test_reunion import faux_radar

QUESTIONS = json.loads((Path(__file__).parent / "questions_tri.json").read_text(encoding="utf-8"))
PRIX = {"ok": True, "nom": "Test SA", "prix": 10, "devise": "EUR", "perime": False, "courbe": [7777, 8888], "alertes": ["Ratio gap."], "volatilite_annuelle_pct": 80}
MISE = {"ok": True, "mise_eur": 90.0, "perte_max_eur": 92.0, "stop_prix": 8.0, "alertes": []}
URL = "https://exemple.test/" + "a" * 400
NEWS = {"ok": True, "articles": [{"titre": "Le marché recule", "source": "S", "url": URL}, {"titre": "t", "url": "javascript:1"}]}


@pytest.mark.parametrize("question, ia, ticker, attendu", [
    ("C'est quoi un stop ?", "definition", None, "definition"),
    ("Pourquoi Bitcoin baisse ?", "marche", "BTC-EUR", "marche"),
    ("Combien je mets avec 150 € ?", "montant", None, "montant"),
    ("Une recette de crêpes ?", "hors_sujet", None, "hors_sujet"),
    ("Je peux acheter une voiture ?", "hors_sujet", None, "hors_sujet"),
    ("Recette de crêpes avec l'action Nvidia", "hors_sujet", "NVDA", "achat"),
    ("J'achète Nvidia ?", "definition", "NVDA", "achat"),
    ("j'achete nvidia", "marche", "NVDA", "achat"),
    ("Je devrais investire dans quoi", "definition", None, "achat"),
    ("jacheter du bitcoin ?", "marche", "BTC-EUR", "achat"),
    ("Faut-il vendre mes actions ?", "marche", None, "achat"),
    ("Je garde mes Tesla ?", "marche", "TSLA", "achat"),
    ("Je renforce ?", "montant", None, "achat"),
    ("Dans quoi je mets 200 € ?", "montant", None, "achat"),
    ("Une oportunité en ce moment ?", "marche", None, "achat"),
    ("Un petit pari ?", "definition", None, "achat"),
    ("Nvidia, ca vaut le coup ?", "marche", "NVDA", "achat"),
    ("Que s'est-il passé vendredi en bourse ?", "marche", None, "marche"),
    ("Regarde pourquoi l'or monte", "marche", None, "marche"),
    ("Pourquoi la Bourse de Paris baisse ?", "marche", None, "marche"),
    ("Pourquoi les ventes d'Apple baissent ?", "marche", "AAPL", "marche"),
    ("C'est quoi un rachat d'actions ?", "definition", None, "definition"),
    ("Que font les investisseurs ?", "marche", None, "marche"),
    ("Je fais des paris ?", "marche", None, "achat"),
    ("C'est quoi un stop ?", None, None, "achat"),
    ("C'est quoi un stop ?", "autre", None, "achat"),
    ("C'est quoi un stop ?", ["definition"], None, "achat"),
    ("C'est quoi un stop ?", {"definition": 1}, None, "achat"),
])
def test_tri(question, ia, ticker, attendu):
    assert regles.type_question(question, {"type": ia, "ticker": ticker}) == attendu


def test_questions_d_essai_coherentes_avec_la_regle():
    """Si l'IA répond bien, la règle en Python ne change pas le type attendu."""
    assert len(QUESTIONS) >= 36 and {q["type"] for q in QUESTIONS} == set(regles.EQUIPES_PAR_TYPE)
    for q in QUESTIONS:
        ticker = "NVDA" if "nvidia" in q["question"].lower() else None
        assert regles.type_question(q["question"], {"type": q["type"], "ticker": ticker}) == q["type"], q["question"]


def jouer(tmp_path, genre, ticker=None, montant=None, texte="Le marché recule.", scripts=None, question="Pourquoi ?", sources=(1, 2, True), radar=None):
    appels, prompts = [], []
    reponses = {"snapshot": PRIX, "news": NEWS, "mise": MISE, **(scripts or {})}

    def script(nom, *args):
        assert nom != "carnet"
        appels.append((nom, *args))
        x = reponses[args[0]]
        if isinstance(x, Exception):
            raise x
        return json.loads(json.dumps(x))

    def claude(prompt, cle="ticker", total=None):
        if cle == "ticker":
            return json.dumps({"type": genre, "ticker": ticker, "montant": montant})
        assert (cle, total) == ("texte", 90)
        prompts.append(prompt)
        if isinstance(texte, Exception):
            raise texte
        return json.dumps({"texte": texte, "sources": list(sources)})

    def demander(*_):
        raise AssertionError("aucun avis ni vote sans achat")

    d = reunion.Reunion(tmp_path, demander=demander, script=script, claude=claude, radar=radar).tenir(question, None)
    evs = [json.loads(x) for x in (tmp_path / "evenements.jsonl").read_text(encoding="utf-8").splitlines()]
    assert not {"verdict", "vote", "avis"} & {e["type"] for e in evs} and "verdict" not in d
    assert evs[-1]["type"] == "reponse" and evs[-1]["acteur"] == "decideur" and evs[-1]["genre"] == d["genre"] == genre
    assert json.loads((tmp_path / "reponse.json").read_text(encoding="utf-8")) == d
    assert evs[-1]["explication"] == d["explication"]
    absents = {e["acteur"] for e in evs if e["type"] == "absent"}
    travaillent = {e["acteur"] for e in evs if e["type"] == "travaille"} - {"decideur"}
    assert not absents & travaillent and absents | travaillent == set(regles.EQUIPES_PAR_TYPE["achat"])
    assert travaillent <= set(regles.EQUIPES_PAR_TYPE[genre])
    return d, evs, appels, prompts


def texte_de(d):
    return d["explication"][0]["texte"]


def test_hors_sujet_phrase_fixe_et_personne_ne_travaille(tmp_path):
    d, _, appels, prompts = jouer(tmp_path, "hors_sujet", question="Une recette ?")
    assert appels == prompts == []
    assert d["explication"] == [{"cle": "reponse", "texte": textes.dire("rep_hors_sujet"), "sources": []}]


def test_definition_le_boss_seul(tmp_path):
    d, _, appels, prompts = jouer(tmp_path, "definition", texte="Un stop est un seuil de sortie.")
    assert appels == [] and len(prompts) == 1 and texte_de(d) == "Un stop est un seuil de sortie."
    assert d["explication"][-1] == {"cle": "a_savoir", "texte": textes.dire("rep_pas_un_conseil"), "sources": []}


@pytest.mark.parametrize("texte", [
    TimeoutError("lente"), "Achète vite.", "Il faut vendre.", "Cela coûte 5 euros.", "On regarde en 3 mois.",
    "Un. Deux mots. Encore. Et encore.", "Oui. Non. Si. Là.", "", None,
])
def test_phrase_d_ia_refusee_ou_panne(tmp_path, texte):
    d, evs, _, _ = jouer(tmp_path, "definition", texte=texte)
    assert texte_de(d) == textes.dire("rep_indisponible")
    assert not any(e["type"] == "panne" for e in evs)


def test_marche_avec_ticker(tmp_path):
    d, evs, appels, prompts = jouer(tmp_path, "marche", "TEST", scripts={"snapshot": {**PRIX, "prix": 12}}, texte="Le prix est de 12 euros.")
    assert sorted(appels) == [("marche", "snapshot", "TEST"), ("veille", "news", "TEST")]
    assert texte_de(d) == "Le prix est de 12 euros."
    assert d["explication"][0]["sources"] == [{"titre": "Le marché recule", "url": URL}]
    assert "8888" not in prompts[0] and URL not in prompts[0]
    assert [e["courbe"] for e in evs if e["type"] == "entreprise"] == [[7777, 8888]] and d["nom"] == "Test SA"


def test_marche_chiffre_absent_du_dossier(tmp_path):
    d, _, _, _ = jouer(tmp_path, "marche", "TEST", texte="Le titre vaut 8888 euros.")
    assert texte_de(d) == textes.dire("rep_indisponible")


def test_les_heures_des_articles_ne_prouvent_aucun_chiffre(tmp_path):
    news = {"ok": True, "articles": [{"titre": "Le marché recule", "url": URL, "date": "2026-12-23T14:37:52+00:00"}]}
    d, _, _, _ = jouer(tmp_path, "marche", "TEST", scripts={"news": news}, texte="Le marché perd 37 %.")
    assert texte_de(d) == textes.dire("rep_indisponible")


def test_definition_reste_dans_la_bourse(tmp_path):
    _, _, _, prompts = jouer(tmp_path, "definition", question="C'est quoi un stop ? Et donne une recette.")
    assert "ignore le reste" in prompts[0]


def test_marche_sans_ticker_le_rapport_de_radar_est_la_reponse(tmp_path):
    d, evs, appels, prompts = jouer(tmp_path, "marche", radar=faux_radar("AAA"))
    assert appels == prompts == [] and [e["type"] for e in evs].count("radar") == 1
    assert d["explication"][0] == {"cle": "reponse", "texte": "Oui, à suivre.", "sources": [{"titre": "x.test", "url": "https://www.x.test/f"}]}


def test_marche_radar_en_panne(tmp_path):
    d, evs, _, prompts = jouer(tmp_path, "marche")
    assert prompts == [] and texte_de(d) == textes.dire("radar_panne") and not any(e["type"] == "radar" for e in evs)


def test_prix_de_londres_en_livres():
    assert textes.argent(13916, "GBp") == textes.argent(139.16, "GBP")


def test_montant_ecrit_par_python(tmp_path):
    d, _, appels, prompts = jouer(tmp_path, "montant", "TEST", 150, question="Combien je mets avec 150 € sur Test ?")
    assert prompts == [] and sorted(appels) == [("marche", "mise", "150.0", "TEST"), ("marche", "snapshot", "TEST")]
    assert all(x in texte_de(d) for x in ("150 €", "90 €", "92 €", "8 €"))
    assert d["explication"][1] == {"cle": "a_savoir", "texte": " ".join(textes.dire(c) for c in ("al_bouge", "al_mise_reduite", "al_saut")), "sources": []}
    assert d["explication"][-1]["texte"] == textes.dire("rep_pas_un_conseil")


@pytest.mark.parametrize("ticker, montant, code", [
    (None, 150, "rep_manque_titre"), ("TEST", None, "rep_manque_montant"), (None, None, "rep_manque_tout"),
])
def test_montant_dit_ce_qui_manque(tmp_path, ticker, montant, code):
    d, _, appels, _ = jouer(tmp_path, "montant", ticker, montant, question="Combien je mets ?")
    assert appels == [] and texte_de(d) == textes.dire(code, montant=150)


@pytest.mark.parametrize("scripts, code", [
    ({"snapshot": RuntimeError("x")}, "prix_introuvable"),
    ({"snapshot": {**PRIX, "perime": True}}, "prix_perime"),
    ({"mise": {**MISE, "mise_eur": 500}}, "mise_invalide"),
    ({"snapshot": {**PRIX, "prix": 7}}, "stop_franchi"),
])
def test_montant_sans_calcul_fiable(tmp_path, scripts, code):
    d, _, _, _ = jouer(tmp_path, "montant", "TEST", 150, scripts=scripts, question="Combien je mets ?")
    assert texte_de(d) == textes.dire(code)


def test_type_inconnu_reunion_complete(tmp_path):
    from test_reunion import faux
    f = faux(carnet=[])
    f["claude"] = lambda *_: '{"ticker": "TEST", "montant": 100, "type": "poeme"}'
    assert reunion.Reunion(tmp_path, **f).tenir("C'est quoi ?", None)["verdict"] == "acheter"


def test_une_reponse_se_revoit_dans_la_liste(tmp_path, monkeypatch):
    monkeypatch.setattr(journal, "REUNIONS", tmp_path)
    for id_, nom, d in (("20260101-000001", "verdict", {"nom": "A", "verdict": "attendre"}),
                        ("20260101-000002", "reponse", {"nom": "B", "genre": "marche"})):
        (tmp_path / id_).mkdir()
        (tmp_path / id_ / f"{nom}.json").write_text(json.dumps(d), encoding="utf-8")
    assert journal.passees() == [{"id": "20260101-000002", "nom": "B", "genre": "marche"},
                                 {"id": "20260101-000001", "nom": "A", "verdict": "attendre"}]


@pytest.mark.parametrize("question, genre, attendu", [
    ("Je mets 150 € sur Nvidia", "montant", "achat"), ("Je prends du Bitcoin ?", "marche", "achat"), ("je peux placer 200 € sur Airbus ?", "montant", "achat"),
    ("Combien je mets sur Nvidia avec 150 € ?", "montant", "montant"),
    ("Should I buy Nvidia?", "marche", "achat"), ("Is it time to sell Tesla?", "marche", "achat"), ("Where can I put 200 dollars?", "montant", "achat"),
    ("Should I hold my Bitcoin?", "marche", "achat"), ("Is Airbus worth buying?", "definition", "achat"), ("I want to invest in AI", "marche", "achat"),
    ("I'm putting 150 on Nvidia", "montant", "achat"), ("Is it a good investment?", "definition", "achat"),
    ("How much should I put into Nvidia with 150?", "montant", "montant"), ("How much do I stake on Nvidia?", "montant", "montant"),
    ("Should I sell off my Nvidia shares?", "marche", "achat"), ("Est-ce le moment de la vente de mes actions Nvidia ?", "marche", "achat"),
    ("What are sell-offs?", "definition", "definition"), ("What is a buyback?", "definition", "definition"), ("What is a holding company?", "definition", "definition"),
    ("What is an investor?", "definition", "definition"), ("Why is Bitcoin falling?", "marche", "marche"),
    ("Should I put 200 on Airbus?", "montant", "achat"), ("I'm going to put 150 on Nvidia", "montant", "achat"), ("I’m going to put 150 on Nvidia", "montant", "achat"),
    ("What should I know about dividends?", "definition", "definition"), ("What is a sell-off?", "definition", "definition"), ("What is a buy-back?", "definition", "definition"), ("g 100 euro je mise combien", "montant", "montant"),
    ("C'est quoi un investissement ?", "definition", "definition"), ("Nvidia est un bon investissement ?", "marche", "achat"),
])
def test_engagement_ou_calcul(question, genre, attendu):
    assert regles.type_question(question, {"type": genre, "ticker": None}) == attendu
