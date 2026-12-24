"""Tests hors ligne de la disponibilité pendant une réunion.

Exécutés par pytest sur dossiers temporaires. Ne lance aucune vraie IA ni vrai script."""

import json

import pytest

from backend import reunion, textes
from tests.test_reunion import evenements, faux

JOUR = "2026-12-23"


@pytest.fixture(autouse=True)
def sans_evaluation(monkeypatch, tmp_path):
    monkeypatch.setattr(reunion, "EVALUATION", tmp_path / "absent.json")


def monde(statuts, question_nomme=None, carnet=None):
    """`statuts` : {ticker: statut ou panne}. Sans titre nommé, la chasse propose ces titres dans l'ordre."""
    f = faux(carnet=[] if carnet is None else carnet)
    script, appels = f["script"], []

    def avec_disponible(nom, *args):
        appels.append((nom, *args))
        if nom != "disponible":
            return script(nom, *args)
        statut = statuts[args[0]]
        if isinstance(statut, Exception):
            raise statut
        return {"ok": True, "statut": statut, "date": JOUR}

    premier, *autres = list(statuts)
    chasse = {"ticker": premier, "phrase": f"piste {premier}",
              "autres": [{"ticker": t, "phrase": f"piste {t}"} for t in autres]}
    f["script"] = avec_disponible
    f["claude"] = lambda prompt, *_: json.dumps(
        {"ticker": question_nomme} if "symbole Yahoo Finance" in prompt else chasse)
    return f, appels


def verifies(appels):
    return [a[1] for a in appels if a[0] == "disponible"]


@pytest.mark.parametrize("statuts, retenu, verifie", [
    ({"AAA": "introuvable", "BBB": "oui", "CCC": "oui"}, "BBB", ["AAA", "BBB", "CCC"]),
    ({"AAA": "inconnu", "BBB": "oui"}, "BBB", ["AAA", "BBB"]),
    ({"AAA": "introuvable", "BBB": "inconnu", "CCC": "introuvable"}, "BBB", ["AAA", "BBB", "CCC"]),
    ({"AAA": RuntimeError("panne"), "BBB": "introuvable"}, "AAA", ["AAA", "BBB"]),
    ({"AAA": "introuvable", "BBB": "introuvable", "CCC": "introuvable", "DDD": "oui"}, "DDD", ["AAA", "BBB", "CCC", "DDD"]),
    ({"AAA": "introuvable", "BBB": "introuvable"}, None, ["AAA", "BBB"]),
])
def test_la_chasse_garde_le_premier_disponible(tmp_path, statuts, retenu, verifie):
    f, appels = monde(statuts)
    d = reunion.Reunion(tmp_path, **f).tenir("trouve-moi une idée", None)
    assert sorted(verifies(appels)) == verifie
    if retenu:
        assert d["ticker"] == retenu
        attendu = "oui" if statuts[retenu] == "oui" else "inconnu"
        assert d["disponible"]["statut"] == attendu
        assert any(e["texte"] == f"piste {retenu}" for e in evenements(tmp_path))
        # avant les scripts coûteux et avant les avis
        assert appels.index(("disponible", retenu)) < appels.index(("marche", "snapshot", retenu))


def test_titre_ecarte_annonce(tmp_path):
    f, _ = monde({"AAA": "introuvable", "BBB": "oui"})
    reunion.Reunion(tmp_path, **f).tenir("trouve-moi une idée", None)
    evs = evenements(tmp_path)
    annonce = next(e for e in evs if e.get("code") == "comparees")
    verdict = next(e for e in evs if e["type"] == "verdict")
    assert {e["ticker"]: e["raison"] for e in verdict["etudiees"]} == {"BBB": textes.dire("ec_retenue") + " piste BBB", "AAA": textes.dire("ec_introuvable")}
    assert annonce["n"] < min(e["n"] for e in evs if e["type"] == "avis")


def test_tous_introuvables_arrete_la_reunion(tmp_path):
    carnet = []
    f, appels = monde({"AAA": "introuvable", "BBB": "introuvable"}, carnet=carnet)
    d = reunion.Reunion(tmp_path, **f).tenir("trouve-moi une idée", 100)
    types = {e["type"] for e in evenements(tmp_path)}
    assert not types & {"avis", "vote", "verdict", "sujet"} and carnet == []
    assert d["genre"] == "aucun_titre" and d["explication"][0]["texte"] == textes.dire("tr_aucun")
    assert evenements(tmp_path)[-1]["type"] == "reponse" and not (tmp_path / "verdict.json").exists()
    assert not any(a[1] == "snapshot" for a in appels if a[0] == "marche")


@pytest.mark.parametrize("statut", ["oui", "introuvable", "inconnu", RuntimeError("panne")])
def test_titre_nomme_la_reunion_continue(tmp_path, statut):
    f, appels = monde({"TEST": statut}, question_nomme="TEST")
    d = reunion.Reunion(tmp_path, **f).tenir("acheter TEST ?", 100)
    attendu = statut if isinstance(statut, str) else "inconnu"
    assert verifies(appels) == ["TEST"]
    assert d["verdict"] == "acheter" and {v["vote"] for v in d["votes"].values() if v} == {"oui"}
    assert d["disponible"]["statut"] == attendu
    dernier = evenements(tmp_path)[-1]
    assert dernier["disponible"] == d["disponible"] == json.loads((tmp_path / "verdict.json").read_text(encoding="utf-8"))["disponible"]
    agir = next(e["texte"] for e in d["explication"] if e["cle"] == "agir")
    assert (textes.dire("expl_agir_introuvable") in agir) == (attendu == "introuvable")
    assert "disponible" not in (tmp_path / "dossier.json").read_text(encoding="utf-8")


def test_la_phrase_d_introuvable_ne_pousse_pas_a_acheter_un_titre_refuse(tmp_path):
    f, _ = monde({"TEST": "introuvable"}, question_nomme="TEST")
    demander = f["demander"]
    f["demander"] = lambda role, p, d, etape: '{"vote": "non", "phrase": "p", "defaut_grave": true}' if etape == "vote" else demander(role, p, d, etape)
    d = reunion.Reunion(tmp_path, **f).tenir("acheter TEST ?", 100)
    agir = next(e["texte"] for e in d["explication"] if e["cle"] == "agir")
    assert d["verdict"] == "eviter" and textes.dire("expl_agir_introuvable") in agir and "courtier" not in agir


@pytest.mark.parametrize("nomme", [None, "AAA"])
def test_autre_courtier_aucune_recherche_ni_blocage(tmp_path, monkeypatch, nomme):
    monkeypatch.setattr(textes, "reglage", lambda nom: {"langue": "fr", "devise": "USD", "courtier": "DEGIRO"}[nom])
    f, appels = monde({"AAA": "introuvable"}, question_nomme=nomme)
    d = reunion.Reunion(tmp_path, **f).tenir("acheter ?", 100)
    assert verifies(appels) == [] and d["ticker"] == "AAA"
    assert d["disponible"] == {"statut": "courtier", "courtier": "DEGIRO"}
    evs = evenements(tmp_path)
    assert evs[0]["devise"] == "USD" and not any(e.get("code") == "verifie_disponibilite" for e in evs)
    argent = next(e["texte"] for e in d["explication"] if e["cle"] == "argent")
    assert "$" in argent and "€" not in argent
