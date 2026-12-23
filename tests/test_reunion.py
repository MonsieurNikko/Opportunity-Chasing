"""Tests hors ligne des règles de vote, de l'orchestration de réunion, des relais d'IA et du serveur local.

Exécutés par pytest sur port éphémère et dossiers temporaires.
Ne lance aucune vraie IA et n'utilise jamais le port 8765."""

import json
import threading
import urllib.error
import urllib.request

import pytest

from backend import ia, journal, regles, reunion, serveur
from backend.chemins import FRONTEND

OUI, NON = {"vote": "oui", "defaut_grave": False}, {"vote": "non", "defaut_grave": False}
GRAVE = {"vote": "non", "defaut_grave": True}


@pytest.mark.parametrize("votes, attendu", [
    ({"quant": OUI, "veille": OUI, "controle": OUI}, "acheter"),
    ({"quant": OUI, "veille": OUI, "controle": OUI, "prevision": OUI}, "acheter"),
    ({"quant": OUI, "veille": OUI, "controle": OUI, "prevision": NON}, "attendre"),
    ({"quant": OUI, "veille": OUI, "controle": NON}, "attendre"),
    ({"quant": OUI, "veille": OUI, "controle": None}, "attendre"),
    ({}, "attendre"),
    ({"quant": GRAVE, "veille": OUI, "controle": GRAVE}, "eviter"),
    ({"quant": NON, "veille": NON, "controle": GRAVE}, "attendre"),
])
def test_verdict(votes, attendu):
    assert regles.conclure(votes) == attendu


def test_prix_perime_bloque_l_achat():
    assert regles.conclure({"quant": OUI, "veille": OUI, "controle": OUI}, perime=True) == "attendre"


def test_prevision_vote_seulement_si_autorisee():
    m = lambda p, v: {"probabilite_hausse_pct": p, "peut_voter": v}
    assert regles.vote_prevision({"modeles": {"a": m(80, False)}}) is None
    assert regles.vote_prevision({"modeles": {"a": m(50, True)}}) is None
    assert regles.vote_prevision({"modeles": {"a": m(60, True), "b": m(40, True)}}) is None
    assert regles.vote_prevision({"modeles": {"a": m(60, True), "b": m(20, False)}})["vote"] == "oui"


@pytest.mark.parametrize("texte", ["", "je refuse", '{"vote": "peut-être", "defaut_grave": false}', '{"vote": "oui"}', '{"vote": "oui", "defaut_grave": "false"}'])
def test_vote_illisible_refuse(texte):
    with pytest.raises(RuntimeError):
        regles.lire_vote(texte)


def faux(vote_controle="oui", controle_muet=False, carnet=None):
    def script(nom, *args):
        if nom == "carnet":
            carnet.append(args)
            return {"ok": True}
        return {"snapshot": {"ok": True, "nom": "Test SA", "prix": 10, "devise": "EUR", "perime": False},
                "mise": {"ok": True, "mise_eur": 90.0, "perte_max_eur": 92.0, "stop_prix": 8.0}}.get(args[0], {"ok": True})

    def demander(role, prompt, dossier, etape):
        if role == "controle" and controle_muet:
            raise RuntimeError("quota épuisé")
        if etape == "avis":
            return 'Voici : {"position": "acheter", "confiance": 60, "phrase": "p", "defaut_grave": false, "liens": [{"titre": "x", "url": "javascript:1"}]}'
        return json.dumps({"vote": vote_controle if role == "controle" else "oui", "phrase": "raison", "defaut_grave": False})
    return {"script": script, "demander": demander, "claude": lambda *_: '{"ticker": "TEST", "montant": 100}'}


@pytest.fixture(autouse=True)
def sans_evaluation(monkeypatch, tmp_path):
    monkeypatch.setattr(reunion, "EVALUATION", tmp_path / "absent.json")


def evenements(d):
    return [json.loads(x) for x in (d / "evenements.jsonl").read_text(encoding="utf-8").splitlines()]


def test_reunion_complete(tmp_path):
    carnet = []
    d = reunion.Reunion(tmp_path, **faux(carnet=carnet)).tenir("question", None)
    assert (d["verdict"], d["mise_eur"], d["perte_max_eur"], d["liens"]) == ("acheter", 90.0, 92.0, [])
    evs = evenements(tmp_path)
    assert [e["n"] for e in evs] == list(range(1, len(evs) + 1))
    assert {e["acteur"] for e in evs if e["type"] == "vote"} == set(regles.VOTANTS)
    assert any(e["type"] == "absent" and e["acteur"] == "prevision" for e in evs)
    assert carnet[0][:3] == ("log", "TEST", "acheter") and "--montant=90.0" in carnet[0]


def test_controle_en_panne_bloque_l_achat(tmp_path):
    d = reunion.Reunion(tmp_path, **faux(controle_muet=True, carnet=[])).tenir("question", None)
    assert d["verdict"] == "attendre" and d["mise_eur"] == 0 and "Veto" in d["raison"]
    assert any(e["type"] == "panne" and e["acteur"] == "controle" for e in evenements(tmp_path))


@pytest.mark.parametrize("contenu, attendu", [
    (None, "modeles_non_valides"),
    ("{abîmé", "modeles_non_valides"),
    ('{"resultats": {}}', "modeles_non_valides"),
    ('{"resultats": {"a": {"21": {"peut_voter": "oui"}}}}', "modeles_ecartes"),
    ('{"resultats": {"a": {"5": {"peut_voter": true}, "21": {"peut_voter": false}}}}', "modeles_ecartes"),
    ('{"resultats": {"a": {"21": {"peut_voter": false}}, "b": {"21": {"peut_voter": true}}}}', None),
])
def test_droit_de_vote_d_oracle(monkeypatch, tmp_path, contenu, attendu):
    f = tmp_path / "evaluation.json"
    if contenu:
        f.write_text(contenu, encoding="utf-8")
    monkeypatch.setattr(reunion, "EVALUATION", f)
    assert reunion.refus_prevision() == attendu


def test_oracle_sans_avis_clair_le_dit(monkeypatch, tmp_path):
    monkeypatch.setattr(reunion, "refus_prevision", lambda: None)
    f = faux(carnet=[])
    script = f["script"]
    f["script"] = lambda nom, *a: {"ok": True, "modeles": {"a": {"probabilite_hausse_pct": 50, "peut_voter": True}}} if nom == "prevision" else script(nom, *a)
    reunion.Reunion(tmp_path, **f).tenir("question", None)
    assert any(e["type"] == "absent" and e.get("code") == "modeles_partages" for e in evenements(tmp_path))


def test_demo_suit_les_vraies_regles():
    evs = [json.loads(x) for x in (FRONTEND / "demo.jsonl").read_text(encoding="utf-8").splitlines()]
    v = next(e for e in evs if e["type"] == "verdict")
    assert evs[0]["demo"] is True and v["verdict"] == regles.conclure(v["votes"])


def test_serveur_refuse_les_autres_sites(monkeypatch, tmp_path):
    monkeypatch.setattr(reunion, "REUNIONS", tmp_path)
    monkeypatch.setattr(serveur, "REUNIONS", tmp_path)
    monkeypatch.setattr(journal, "REUNIONS", tmp_path)
    monkeypatch.setattr(serveur.Page.salle, "lancer", lambda q, m: "20260101-000000")
    s = serveur.Serveur(("127.0.0.1", 0), serveur.Page)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    port = s.server_address[1]
    bon = {"Origin": f"http://127.0.0.1:{port}", "X-Jeton": serveur.Page.jeton}

    def code(chemin, entetes, corps=None):
        try:
            return urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}{chemin}", corps, entetes), timeout=5).status
        except urllib.error.HTTPError as e:
            return e.code
    try:
        assert code("/lancer", bon, b'{"question": "x"}') == 200
        assert code("/lancer", {**bon, "Origin": "https://mechant.example"}, b"{}") == 403
        assert code("/lancer", {**bon, "X-Jeton": "faux"}, b"{}") == 403
        assert code("/", {"Host": "mechant.example"}) == 403
        assert code("/../backend/serveur.py", {}) == 404
        assert code("/etat?id=../../x", {}) == 400
    finally:
        s.shutdown()
        s.server_close()


def test_qwen_eteint_ou_illisible_passe_le_relais(monkeypatch, tmp_path):
    bon = '{"vote": "non", "phrase": "p", "defaut_grave": false}'
    monkeypatch.setattr(ia.claude, "repondre", lambda prompt, **_: '{"ticker": "RELAIS"}')
    monkeypatch.setattr(ia.agent_run, "repondre", lambda prompt, *, agent="", **_: json.dumps({**json.loads(bon), "phrase": agent}))

    for reponse, attendu in ((bon, "p"), ("bla", "antigravity"), (None, "antigravity")):
        def faux_local(prompt, **_):
            if reponse is None:
                raise OSError("éteint")
            return reponse
        monkeypatch.setattr(ia.qwen, "repondre", faux_local)
        assert json.loads(ia.demander("quant", "p", tmp_path, "vote"))["phrase"] == attendu
        assert "RELAIS" in ia.petite_tache("p")


def test_question_refusee(monkeypatch, tmp_path):
    monkeypatch.setattr(reunion, "REUNIONS", tmp_path)
    for q, m in (("  ", None), ("ok", -5), ("ok", float("nan")), ("ok", "150"), ("ok", True)):
        with pytest.raises(ValueError):
            reunion.creer(q, m)
