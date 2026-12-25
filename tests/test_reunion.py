"""Tests hors ligne des règles de vote, de l'orchestration de réunion, des relais d'IA et du serveur local.

Exécutés par pytest sur port éphémère et dossiers temporaires.
Ne lance aucune vraie IA et n'utilise jamais le port 8765."""

import http.client
import http.server
import json
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

import pytest

from backend import ia, journal, processus, regles, reunion, serveur
from backend.chemins import FRONTEND

OUI, NON = {"vote": "oui", "defaut_grave": False}, {"vote": "non", "defaut_grave": False}
GRAVE = {"vote": "non", "defaut_grave": True}
PRIX = {"ok": True, "nom": "Test SA", "prix": 10, "devise": "EUR", "perime": False}
MISE = {"ok": True, "mise_eur": 90.0, "perte_max_eur": 92.0, "stop_prix": 8.0}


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
    assert regles.vote_prevision({"modeles": {"a": m(60, True), "b": {"peut_voter": True}}}) is None


@pytest.mark.parametrize("texte", ["", "je refuse", '{"vote": "peut-être", "defaut_grave": false}', '{"vote": "oui"}', '{"vote": "oui", "defaut_grave": "false"}'])
def test_vote_illisible_refuse(texte):
    with pytest.raises(RuntimeError):
        regles.lire_vote(texte)


@pytest.mark.parametrize("p", [None, True, "60", -1, 101, float("inf"), float("nan")])
def test_prevision_invalide_impose_l_abstention(p):
    modeles = {"a": {"peut_voter": True, "probabilite_hausse_pct": p}}
    assert regles.vote_prevision({"modeles": modeles}) is None


@pytest.mark.parametrize("lire, premier, dernier", [
    (regles.lire_vote, NON, OUI),
    (regles.lire_avis, {"position": "attendre", "confiance": 60, "defaut_grave": False},
     {"position": "acheter", "confiance": 60, "defaut_grave": False}),
])
def test_reponses_contradictoires_refusees(lire, premier, dernier):
    a, b = json.dumps(premier), json.dumps(dernier)
    with pytest.raises(RuntimeError):
        lire(f"{a}\nCitation : {b}")
    assert lire(f"{a}\n{a}") == lire(a)
    assert regles.extraire_json(f"{a}\n{b}", next(iter(dernier))) == dernier


@pytest.mark.parametrize("brut, propre", [
    ("Le gain visé reste sous le double de la perte prévue (objectif_2x, frais_pct).", "Le gain visé reste sous le double de la perte prévue."),
    ("Je compte 20,28 € pour 13,14 € de perte (objectif_2x, mise).", "Je compte 20,28 € pour 13,14 € de perte."),
    ("Le volume_ratio vaut 3,2 (stop_pct 7,43 %).", "Le volume ratio vaut 3,2 (stop pct 7,43 %)."),
    ("Résultats (T4 2026) : https://ex.com/Foo_(a_b)?utm_source=x_y", "Résultats (T4 2026) : https://ex.com/Foo_(a_b)?utm_source=x_y"),
    ("(a_b" + "_et_et" * 25 + " !)", "(a b" + " et et" * 25 + " !)"),  # un filtre mal écrit y passerait des heures
])
def test_aucun_nom_de_champ_dans_les_phrases(brut, propre):
    assert regles.lire_vote(json.dumps({**NON, "phrase": brut}))["phrase"] == propre
    a = regles.lire_avis(json.dumps({"position": "attendre", "confiance": 60, "defaut_grave": False, "phrase": brut,
                                     "arguments": [brut], "change_avis": brut, "evenement": brut}))
    assert (a["phrase"], a["arguments"], a["change_avis"], a["evenement"]) == (propre, [propre], propre, propre)


def test_cible_du_vote_vient_de_l_ia(tmp_path):
    assert regles.lire_vote(json.dumps({**OUI, "cible": "veille"}))["cible"] == "veille"
    assert "cible" not in regles.lire_vote(json.dumps({**OUI, "cible": "decideur"}))
    f = faux(carnet=[])
    demander = f["demander"]
    f["demander"] = lambda role, p, d, etape: demander(role, p, d, etape) if etape == "avis" else json.dumps({**OUI, "cible": "veille"})
    d = reunion.Reunion(tmp_path, **f).tenir("question", None)
    evs = [json.loads(x) for x in (tmp_path / "evenements.jsonl").read_text(encoding="utf-8").splitlines()]
    assert {e["acteur"]: e.get("cible") for e in evs if e["type"] == "vote"} == {"quant": "veille", "veille": None, "controle": "veille"}
    assert all("cible" not in (v or {}) for v in d["votes"].values())


def test_programme_en_erreur_refuse_meme_avec_un_vote(monkeypatch):
    class Programme:
        returncode = 1
        sortie = json.dumps(OUI)

        def communicate(self, entree, timeout):
            return self.sortie, "interrompu"

    monkeypatch.setattr(processus, "ouvrir", lambda *a, **k: Programme())
    monkeypatch.setattr(processus, "arreter", lambda p: True)
    with pytest.raises(RuntimeError, match="interrompu"):
        processus.executer(["ia"], delai=1)
    Programme.sortie = '{"ok": true}\n{"ok": false, "erreur": "prix absent"}'
    with pytest.raises(RuntimeError, match="prix absent"):
        processus.script("marche", "snapshot", "TEST")


def faux_radar(*tickers, **plus):
    """Un rapport de Radar qui propose ces titres. `plus` change une piste : AAA={"risque": "..."}."""
    pistes = [{"entreprise": f"Société {t}", "ticker": t, "pourquoi": f"piste {t}", "risque": "Dette.", "date": "2099-01-05",
               "evenement": "Résultats", "sources": ["https://www.x.test/a"], **plus.get(t, {})} for t in tickers]

    def radar(question, cherche):
        cherche()
        return {"faits": [{"texte": "Oui, à suivre.", "sources": ["https://www.x.test/f"]}, {"texte": "Port fermé.", "sources": ["https://x.test/p"]}],
                "pistes": pistes, "limites": ["Prévisions fragiles."], "a_verifier": "note interne",
                "appels": [{"modele": "opus", "input_tokens": 9, "output_tokens": 3}]}
    return radar


def faux(vote_controle="oui", controle_muet=False, carnet=None, marche=None):
    def script(nom, *args):
        if nom == "carnet":
            carnet.append(args)
            return {"ok": True}
        if nom == "marche" and marche and args[0] in marche:
            return next(marche[args[0]])
        return {"snapshot": PRIX.copy(), "mise": MISE.copy()}.get(args[0], {"ok": True})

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


def test_chasse_et_reunion_transmettent_le_monde_et_les_noms_affiches(tmp_path):
    f = faux(carnet=[])
    prompts, boss = {}, []
    monde = {"ports": [{"titre": "Port fermé"}]}

    def script(nom, *args):
        if args[0] == "news":
            return {"monde": monde}
        return f["script"](nom, *args)

    def claude(prompt, *_):
        boss.append(prompt)
        return ['{"ticker": null}', '{"pourquoi": {}}'][len(boss) - 1]

    def demander(role, prompt, dossier, etape):
        prompts[role, etape] = prompt
        return f["demander"](role, prompt, dossier, etape)

    d = reunion.Reunion(tmp_path, demander, script, claude, radar=faux_radar("TEST")).tenir("Trouve une opportunité avec 150 €", 150)
    assert d["ticker"] == "TEST" and d["verdict"] == "acheter"
    for prompt in [boss[-1], *prompts.values()]:
        assert '"ports":[{"titre":"Port fermé"}]' in prompt and "lien direct" in prompt
    assert '"pourquoi":"piste TEST"' in prompts["quant", "avis"] and "note interne" not in "".join(prompts.values())

    def equipes(prompt, balise):
        return set(json.loads(prompt.split(f"<{balise}>")[1].split(f"</{balise}>")[0]))

    assert equipes(prompts["controle", "avis"], "avis_des_autres") == {"Alpha", "Radar"}
    for role in regles.VOTANTS:
        vote = prompts[role, "vote"]
        assert equipes(vote, "avis_de_tous") == {"Alpha", "Radar", "Veto"}
        assert all(c in vote for c in ("quant = Alpha", "veille = Radar", "controle = Veto"))
    assert equipes(boss[-1], "avis") == equipes(boss[-1], "votes") == {"Alpha", "Radar", "Veto"}


def test_reunion_complete(tmp_path):
    carnet = []
    d = reunion.Reunion(tmp_path, **faux(carnet=carnet)).tenir("question", None)
    assert (d["verdict"], d["mise_eur"], d["perte_max_eur"], d["liens"]) == ("acheter", 90.0, 92.0, [])
    evs = evenements(tmp_path)
    assert d["raison"] == evs[-1]["texte"] == "raison"
    assert "--raison=raison" in carnet[0]
    assert [e["n"] for e in evs] == list(range(1, len(evs) + 1))
    assert {e["acteur"] for e in evs if e["type"] == "vote"} == set(regles.VOTANTS)
    assert any(e["type"] == "absent" and e["acteur"] == "prevision" for e in evs)
    assert carnet[0][:3] == ("log", "TEST", "acheter") and "--montant=90.0" in carnet[0]


@pytest.mark.parametrize("mise", [
    None, {}, {"mise_eur": 0}, {"mise_eur": -1}, {"mise_eur": 101}, {"mise_eur": "90"},
    {"mise_eur": True}, {"mise_eur": float("nan")}, {"perte_max_eur": 0},
    {"perte_max_eur": float("inf")}, {"stop_prix": float("nan")}, {"mise_eur": 10**400},
])
def test_mise_absente_ou_incoherente_bloque_l_achat(tmp_path, mise):
    if mise:
        mise = {**MISE, **mise}
    f = faux(marche={"mise": iter([mise, MISE])})
    d = reunion.Reunion(tmp_path, **f, noter=False).tenir("question", None)
    assert d["montant_donne"] is True
    assert d["verdict"] == "attendre" and "mise" in d["raison"].lower()
    assert d["mise_eur"] == d["perte_max_eur"] == 0 and d["stop_prix"] is None


@pytest.mark.parametrize("prix", [None, {**PRIX, "prix": float("inf")}, {**PRIX, "prix": 0}])
def test_prix_inutilisable_nefface_pas_le_montant(tmp_path, prix):
    f = faux(marche={"snapshot": iter([prix, PRIX])})
    d = reunion.Reunion(tmp_path, **f, noter=False).tenir("question", 100)
    assert d["montant_donne"] is True and d["verdict"] == "attendre"


def test_achat_annonce_et_note_avec_les_chiffres_relus(tmp_path):
    carnet = []
    prix = {**PRIX, "prix": 12, "date_prix": "2026-03-20"}
    mise = {**MISE, "mise_eur": 80, "perte_max_eur": 82, "stop_prix": 9}
    f = faux(carnet=carnet, marche={"snapshot": iter([PRIX, prix]), "mise": iter([MISE, mise])})
    d = reunion.Reunion(tmp_path, **f).tenir("question", 100)
    assert (d["verdict"], d["prix"], d["date_prix"]) == ("acheter", 12, "2026-03-20")
    assert (d["mise_eur"], d["perte_max_eur"], d["stop_prix"]) == (80, 82, 9)
    assert "--montant=80" in carnet[0]


@pytest.mark.parametrize("prix, mise, code", [
    (None, MISE, "prix_introuvable"),
    ({**PRIX, "prix": float("nan")}, MISE, "prix_introuvable"),
    ({**PRIX, "perime": True}, MISE, "prix_perime"),
    ({**PRIX, "prix": 7}, {**MISE, "stop_prix": 6}, "stop_franchi"),
    (PRIX, {**MISE, "prix": 7, "stop_prix": 6}, "stop_franchi"),
    (PRIX, None, "mise_invalide"),
    (PRIX, {**MISE, "mise_eur": 110}, "mise_invalide"),
])
def test_relecture_bloque_l_achat(tmp_path, prix, mise, code):
    f = faux(marche={"snapshot": iter([PRIX, prix]), "mise": iter([MISE, mise])})
    d = reunion.Reunion(tmp_path, **f, noter=False).tenir("question", 100)
    assert d["verdict"] == "attendre" and d["mise_eur"] == 0
    assert evenements(tmp_path)[-1]["code"] == code and d["raison"]
    if code == "stop_franchi":
        assert d["prix"] == 7


def test_sans_montant_seul_le_prix_est_relu(tmp_path):
    f = faux(marche={"snapshot": iter([PRIX, {**PRIX, "prix": 11}])})
    f["claude"] = lambda *_: '{"ticker": "TEST"}'
    d = reunion.Reunion(tmp_path, **f, noter=False).tenir("question", None)
    assert d["verdict"] == "acheter" and d["prix"] == 11 and not d["montant_donne"]
    assert not any(e.get("code") == "calcule_mise" for e in evenements(tmp_path))


def test_eviter_garde_la_raison_du_vote_meme_sur_prix_perime(tmp_path):
    f = faux(marche={"snapshot": iter([{**PRIX, "perime": True}]), "mise": iter([None])})
    demander = f["demander"]

    def repondre(role, prompt, dossier, etape):
        if etape == "vote" and role in ("controle", "quant"):
            return json.dumps({**GRAVE, "phrase": f"Défaut grave selon {role}"})
        return demander(role, prompt, dossier, etape)

    f["demander"] = repondre
    d = reunion.Reunion(tmp_path, **f, noter=False).tenir("question", 100)
    assert d["verdict"] == "eviter"
    assert d["raison"] == evenements(tmp_path)[-1]["texte"] == "Défaut grave selon controle"


def test_controle_en_panne_bloque_l_achat(tmp_path):
    d = reunion.Reunion(tmp_path, **faux(controle_muet=True, carnet=[])).tenir("question", None)
    assert d["verdict"] == "attendre" and d["mise_eur"] == 0 and "Veto" in d["raison"]
    assert any(e["type"] == "panne" and e["acteur"] == "controle" for e in evenements(tmp_path))


@pytest.mark.parametrize("contenu, attendu", [
    (None, "modeles_non_valides"),
    ("{abîmé", "modeles_non_valides"),
    ('{"resultats": {}}', "modeles_non_valides"),
    ('{"resultats": {"chronos-3-base": {"21": {"peut_voter": true}}}}', "modeles_non_valides"),  # anciens modèles
    ('{"resultats": {"chronos-3-large": {"21": {"peut_voter": true}}}}', "modeles_non_valides"),  # test inachevé
    ('{"resultats": {"chronos-3-large": {"21": {"peut_voter": "oui"}}, "kronos-base": {"21": {"peut_voter": false}}}}', "modeles_ecartes"),
    ('{"resultats": {"chronos-3-large": {"5": {"peut_voter": true}, "21": {"peut_voter": false}}, "kronos-base": {"21": {"peut_voter": false}}}}', "modeles_ecartes"),
    ('{"resultats": {"chronos-3-large": {"21": {"peut_voter": false}}, "kronos-base": {"21": {"peut_voter": true}}}}', None),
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


def test_achat_sans_phrase_garde_une_raison(tmp_path):
    f = faux(carnet=[])
    demander = f["demander"]
    f["demander"] = lambda role, p, d, etape: demander(role, p, d, etape) if etape == "avis" else '{"vote": "oui", "phrase": "", "defaut_grave": false}'
    d = reunion.Reunion(tmp_path, **f).tenir("question", None)
    assert d["verdict"] == "acheter" and d["raison"]


def test_message_d_erreur_de_claude_garde():
    code = "import sys; print('{\"is_error\": true, \"result\": \"limite atteinte\"}'); sys.exit(1)"
    with pytest.raises(RuntimeError, match="limite atteinte"):
        processus.executer([sys.executable, "-c", code], delai=30)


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
        assert code("/reglages", {**bon, "X-Jeton": "faux"}, b"{}") == 403
        assert code("/reglages", {}) == 200 and code("/reglages", bon, b"{}") == 400
        assert code("/", {"Host": "mechant.example"}) == 403
        assert code("/../backend/serveur.py", {}) == 404
        assert code("/etat?id=../../x", {}) == 400
    finally:
        s.shutdown()
        s.server_close()


def test_qwen_eteint_ou_illisible_passe_le_relais(monkeypatch, tmp_path):
    bon = '{"vote": "non", "phrase": "p", "defaut_grave": false}'
    r = ia.reglages.Reglages("fr", "http://127.0.0.1:8081", 60, {
        "decideur": ia.reglages.Equipe((("qwen", ""), ("claude", "sonnet")), 60),
        "quant": ia.reglages.Equipe((("qwen", ""), ("antigravity", "gemini-4-neon-medium")), 60),
    })
    monkeypatch.setattr(ia.reglages, "actuels", lambda: r)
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


def test_qwen_trop_lent_passe_le_relais(monkeypatch, tmp_path):
    fini = threading.Event()

    class Lent(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"data": [{"id": "local"}]}')

        def do_POST(self):
            fini.wait(20)

        def log_message(self, *_):
            pass

    faux = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Lent)
    threading.Thread(target=faux.serve_forever, daemon=True).start()
    monkeypatch.setattr(ia.reglages, "actuels", lambda: ia.reglages.Reglages("fr", f"http://127.0.0.1:{faux.server_port}", 60, {
        "quant": ia.reglages.Equipe((("qwen", ""), ("antigravity", "gemini-4-neon-medium")), 1)}))
    monkeypatch.setattr(ia.qwen, "actuels", ia.reglages.actuels)
    monkeypatch.setattr(ia.agent_run, "repondre", lambda prompt, **_: '{"vote": "non", "phrase": "relais", "defaut_grave": false}')
    appels = []
    try:
        assert "relais" in ia.demander("quant", "p", tmp_path, "vote", journal=lambda *a, **k: appels.append((k["ia"], k["ok"], k["duree"])))
    finally:
        fini.set()
        faux.shutdown()
        faux.server_close()
    assert [x[:2] for x in appels] == [("qwen", False), ("antigravity/gemini-4-neon-medium", True)]
    assert 0.9 <= appels[0][2] < 10


def test_appels_du_boss_avec_relais(monkeypatch, tmp_path):
    heure = [0]
    monkeypatch.setattr(ia.time, "monotonic", lambda: heure[0])
    monkeypatch.setattr(ia.reglages, "actuels", lambda: ia.reglages.Reglages("fr", "", 60, {
        "decideur": ia.reglages.Equipe((("claude", "opus"), ("claude", "sonnet")), 60)}))

    def executer(cmd, prompt, **options):
        heure[0] += 2
        if "opus" in cmd:
            return '{"result":"illisible","usage":{"input_tokens":12,"output_tokens":3}}'
        return json.dumps({"result": '{"ticker":null}', "usage": {"input_tokens": 15}})

    monkeypatch.setattr(ia.claude, "executer", executer)
    r = reunion.Reunion(tmp_path)
    assert r.comprendre("question")["ticker"] is None
    essais = [json.loads(x) for x in r.j.chemin.read_text(encoding="utf-8").splitlines()]
    assert [(e["ia"], e["ok"], e["entree"], e["sortie"]) for e in essais] == [
        ("claude/opus", False, 12, 3), ("claude/sonnet", True, 15, None)]
    assert all((e["type"], e["acteur"], e["etape"], e["duree"]) == ("appel", "decideur", "tri", 2) for e in essais)


@pytest.mark.parametrize("autre, attendu", [("ailleurs", 42), ("ici", None)])
def test_agent_run_ne_compte_que_son_appel_meme_en_echec(monkeypatch, tmp_path, autre, attendu):
    monkeypatch.setenv("AGENTS_HOME", str(tmp_path))
    registre = tmp_path / "ledger.jsonl"
    registre.write_text('{"id":"autre"}\n', encoding="utf-8")

    def executer(cmd, **options):
        with registre.open("a", encoding="utf-8") as f:
            for identifiant, n in (("ici", 42), (autre, 99)):
                print(json.dumps({"id": identifiant, "agent": "codex", "usage": {"input_tokens": n, "output_tokens": 0}}), file=f)
        raise processus.EchecCommande("panne", "[agent-run ici codex error exit=1 1s thread=null out_tokens=0 files=0]")

    monkeypatch.setattr(ia.agent_run, "executer", executer)
    monkeypatch.setattr(ia.reglages, "actuels", lambda: ia.reglages.Reglages("fr", "", 60, {
        "quant": ia.reglages.Equipe((("codex", ""),), 60)}))
    r = reunion.Reunion(tmp_path)
    with pytest.raises(RuntimeError, match="panne"):
        r.demander("quant", "p", tmp_path, "vote")
    e = json.loads(r.j.chemin.read_text(encoding="utf-8"))
    assert (e["acteur"], e["etape"], e["ok"], e["entree"], e["sortie"]) == ("quant", "vote", False, attendu, None)


def test_tokens_de_claude_sur_erreur_et_relais_qwen(monkeypatch, tmp_path):
    from io import BytesIO
    from types import SimpleNamespace

    def panne(*args, **options):
        raise processus.EchecCommande("panne", '{"usage":{"input_tokens":10,"cache_read_input_tokens":22,"output_tokens":5}}')

    reglages = ia.reglages.Reglages("fr", "http://localhost", 60, {
        "decideur": ia.reglages.Equipe((("claude", "opus"), ("qwen", "")), 60)})
    monkeypatch.setattr(ia.reglages, "actuels", lambda: reglages)
    monkeypatch.setattr(ia.qwen, "actuels", lambda: reglages)
    monkeypatch.setattr(ia.claude, "executer", panne)
    reponses = iter([b'{"data":[{}]}', json.dumps({"choices": [{"message": {"content": '{"texte":"ok"}'}}],
                     "usage": {"prompt_tokens": 25, "completion_tokens": 2}}).encode()])
    ouvrir = lambda *a, **k: BytesIO(next(reponses))
    monkeypatch.setattr(urllib.request, "build_opener", lambda *_: SimpleNamespace(open=ouvrir))
    r = reunion.Reunion(tmp_path)
    r.claude("question", "texte", 90)
    essais = [json.loads(x) for x in r.j.chemin.read_text(encoding="utf-8").splitlines()]
    assert [(e["etape"], e["ia"], e["ok"], e["entree"], e["sortie"]) for e in essais] == [
        ("explication", "claude/opus", False, 32, 5), ("explication", "qwen", True, 25, 2)]


def test_un_delai_total_borne_toutes_les_ia(monkeypatch):
    heure, recus = [0.0], []
    def lente(prompt, *, delai, **_):
        recus.append(delai)
        heure[0] += delai
        raise TimeoutError("lente")
    monkeypatch.setattr(ia.time, "monotonic", lambda: heure[0])
    for module in (ia.qwen, ia.claude):
        monkeypatch.setattr(module, "repondre", lente)
    with pytest.raises(TimeoutError):
        ia.petite_tache("p", "x", 90)
    assert sum(recus) == 90


def test_question_refusee(monkeypatch, tmp_path):
    monkeypatch.setattr(reunion, "REUNIONS", tmp_path)
    for q, m in (("  ", None), ("ok", -5), ("ok", float("nan")), ("ok", "150"), ("ok", True)):
        with pytest.raises(ValueError):
            reunion.creer(q, m)


def test_carnet_recoit_candidats_votes_et_evenement(tmp_path):
    carnet = []
    scan = {"ok": True, "candidats": [{"ticker": "PREM", "devise": "USD"}, {"ticker": "TEST", "devise": "EUR"}]}
    f = faux(carnet=carnet, controle_muet=True, marche={"scan": iter([scan])})
    f |= {"claude": lambda *_: '{"ticker": null}', "radar": faux_radar("TEST")}
    demander = f["demander"]
    url = "https://x.test/a"
    f["demander"] = lambda role, p, d, etape: json.dumps(
        {"position": "attendre", "confiance": 50, "phrase": "p", "defaut_grave": False, "evenement": "Résultats « T1 »",
         "evenement_date": "2026-03-12", "evenement_type": "resultats",
         "liens": [{"titre": "t", "url": url}]}) if (role, etape) == ("veille", "avis") else demander(role, p, d, etape)
    reunion.Reunion(tmp_path, **f).tenir("question", None)
    info = json.loads(carnet[0][-1].removeprefix("--reunion="))
    assert info["candidats"] == [{"rang": 1, "ticker": "PREM", "devise": "USD"}, {"rang": 2, "ticker": "TEST", "devise": "EUR"}]
    assert info["votes"] == {"quant": "oui", "veille": "oui", "controle": "absent", "prevision": "absent"}
    assert (info["evenement"], info["evenement_date"], info["evenement_type"], info["source"]) == ("Résultats « T1 »", "2026-03-12", "resultats", url)
    assert list2cmdline_court(carnet[0])


def test_date_ou_type_d_evenement_douteux_ecarte():
    avis = {"position": "attendre", "confiance": 50, "defaut_grave": False}
    for jour, genre in (("12 mars 2026", "rumeur"), (20260312, ["essai"]), ("2026-13-01", None)):
        a = regles.lire_avis(json.dumps({**avis, "evenement_date": jour, "evenement_type": genre}))
        assert (a["evenement_date"], a["evenement_type"]) == (None, None)


def list2cmdline_court(args):
    return len(subprocess.list2cmdline(args)) < 30_000


def test_ligne_de_commande_du_carnet_reste_courte(tmp_path):
    carnet = []
    f = faux(carnet=carnet)
    demander = f["demander"]
    f["demander"] = lambda role, p, d, etape: json.dumps(
        {"position": "acheter", "confiance": 50, "phrase": "\"" * 500, "defaut_grave": False, "evenement": "é" * 500,
         "change_avis": "\\\"" * 500, "liens": [{"titre": "t", "url": "https://x.test/" + "a" * 40_000}]}) \
        if etape == "avis" else demander(role, p, d, etape)
    reunion.Reunion(tmp_path, **f).tenir("question", None)
    info = json.loads(carnet[0][-1].removeprefix("--reunion="))
    assert info["source"] is None and info["candidats"] is None
    assert list2cmdline_court(carnet[0])


@pytest.fixture
def salle_reseau(monkeypatch, tmp_path):
    """Serveur sur 127.0.0.1 qui se croit sur le réseau : adresse 192.0.2.1, clients vus comme 192.0.2.7."""
    monkeypatch.setattr(serveur, "REUNIONS", tmp_path)
    monkeypatch.setattr(journal, "REUNIONS", tmp_path)
    lancees = []
    monkeypatch.setattr(serveur.Page.salle, "lancer", lambda q, m: lancees.append(q) or "20260101-000000")
    monkeypatch.setattr(serveur.Page, "acces", serveur.Acces())

    class Reseau(serveur.Serveur):
        def get_request(self):
            return super().get_request()[0], ("192.0.2.7", 5000)

    s = Reseau(("127.0.0.1", 0), serveur.Page)
    port = s.server_address[1]
    s.server_address = ("192.0.2.1", port)
    threading.Thread(target=s.serve_forever, daemon=True).start()

    def demander(chemin, corps=None, **entetes):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            c.request("GET" if corps is None else "POST", chemin, corps,
                      {"Host": f"192.0.2.1:{port}", "Origin": f"http://192.0.2.1:{port}", **entetes})
            r = c.getresponse()
            return r.status, r.read().decode("utf-8", "replace"), dict(r.getheaders())
        finally:
            c.close()

    yield demander, serveur.Page.acces, port, lancees
    s.shutdown()
    s.server_close()


def test_telephone_sans_session_rien(salle_reseau):
    demander, acces, port, lancees = salle_reseau
    jeton = serveur.Page.jeton
    statut, page, entetes = demander("/")
    assert statut == 200 and 'name="code"' in page and jeton not in page and acces.code not in page
    assert entetes["Referrer-Policy"] == "same-origin"  # sinon le navigateur envoie « Origin: null » avec le formulaire
    for chemin in ("/index.html", "/app.js", "/code.html", "/etat", "/etat?id=20260101-000000", "/passees", "/reglages", "/demo.jsonl"):
        statut, corps, _ = demander(chemin)
        assert statut == 401 and jeton not in corps, chemin
    for chemin in ("/lancer", "/reglages", "/arreter"):
        assert demander(chemin, b"{}", **{"X-Jeton": jeton})[0] == 403, chemin
    assert demander("/passees", Host=f"127.0.0.1:{port}")[0] == 401  # se dire local ne suffit pas
    assert demander("/passees", Cookie=f"salle={acces.session}")[0] == 401  # pas encore de session ouverte
    assert demander("/style.css")[0] == 200 and not lancees


def test_routes_suite_et_discussions_protegees_et_sans_ia(salle_reseau, monkeypatch):
    demander, acces, _, _ = salle_reseau
    assert demander("/suite?id=20260101-000001")[0] == 401
    assert demander("/discussions")[0] == 401
    assert demander("/suite", b'{"id":"20260101-000001","question":"x"}', **{"X-Jeton": serveur.Page.jeton})[0] == 403
    statut, _, entetes = demander("/code", f"code={acces.code}".encode())
    assert statut == 303
    cookie = entetes["Set-Cookie"].split(";")[0]
    bon = {"Cookie": cookie, "X-Jeton": serveur.Page.jeton}
    corps = b'{"id":"20260101-000001","question":"x"}'
    assert demander("/suite", corps, Cookie=cookie)[0] == 403
    assert demander("/suite", corps, **{**bon, "X-Jeton": "faux"})[0] == 403
    assert demander("/suite", corps, **{**bon, "Origin": "https://mechant.example"})[0] == 403
    assert demander("/suite?id=../../x", **bon)[0] == 400
    assert demander("/suite", b'{"id":"../../x","question":"x"}', **bon)[0] == 400
    monkeypatch.setattr(serveur.suite, "ouvrir", lambda _: {"modele": "sonnet", "echanges": []})
    monkeypatch.setattr(serveur.suite, "discussions", lambda _: [])
    monkeypatch.setattr(serveur.suite, "demander", lambda *_: {"texte": "Réponse."})
    statut, corps, _ = demander("/suite?id=20260101-000001", **bon)
    assert statut == 200 and set(json.loads(corps)) == {"modele", "echanges"}
    statut, corps, _ = demander("/discussions", **bon)
    assert statut == 200 and isinstance(json.loads(corps), list)
    statut, corps, _ = demander("/suite", b'{"id":"20260101-000001","question":"x"}', **bon)
    assert statut == 200 and json.loads(corps) == {"texte": "Réponse."}


def test_telephone_code_une_fois_puis_session(salle_reseau):
    demander, acces, port, lancees = salle_reseau
    bon = f"code={acces.code}".encode()
    for entetes in ({"Origin": "https://mechant.example"}, {"Origin": "null"}, {"Host": "mechant.example", "Origin": "http://mechant.example"}):
        assert demander("/code", bon, **entetes)[0] == 403 and not acces.utilise
    statut, _, entetes = demander("/code", bon)
    assert statut == 303 and entetes["Location"] == "/"
    assert "HttpOnly" in entetes["Set-Cookie"] and "SameSite=Strict" in entetes["Set-Cookie"]
    cookie = entetes["Set-Cookie"].split(";")[0]
    statut, _, entetes = demander("/code", bon)  # réutilisé
    assert statut == 403 and "Set-Cookie" not in entetes
    avec = {"Cookie": f"autre=1; {cookie}", "X-Jeton": serveur.Page.jeton}
    assert serveur.Page.jeton in demander("/", **avec)[1]
    assert demander("/passees", **avec)[0] == 200 and demander("/etat", **avec)[0] == 200
    assert demander("/lancer", b'{"question": "x"}', **avec)[0] == 200 and lancees == ["x"]
    assert demander("/lancer", b"{}", **{**avec, "Origin": "https://mechant.example"})[0] == 403
    assert demander("/lancer", b"{}", **{**avec, "X-Jeton": "faux"})[0] == 403
    assert demander("/", **{**avec, "Host": "mechant.example"})[0] == 403
    assert demander("/passees", Cookie="salle=faux")[0] == 401


def test_telephone_code_expire_ou_trop_d_essais(salle_reseau):
    demander, acces, port, _ = salle_reseau
    faux = f"code={(int(acces.code) + 1) % 10**8:08}".encode()
    acces.expire = time.monotonic() - 1
    assert demander("/code", f"code={acces.code}".encode())[0] == 403
    acces.expire = time.monotonic() + 60
    for _ in range(serveur.CODE_ESSAIS):
        statut, page, _ = demander("/code", faux)
        assert statut == 403 and 'role="alert"' in page
    assert demander("/code", f"code={acces.code}".encode())[0] == 403 and not acces.utilise  # même le bon code


@pytest.mark.parametrize("options, ecoutes", [([], ["127.0.0.1"]), (["--telephone"], ["127.0.0.1", "192.0.2.1"])])
def test_ecoute_reseau_seulement_sur_demande(monkeypatch, capsys, options, ecoutes):
    vus = []

    class Faux:
        def __init__(self, adresse, page):
            vus.append(adresse)

        def serve_forever(self):
            pass

    monkeypatch.setattr(serveur, "Serveur", Faux)
    monkeypatch.setattr(serveur, "adresse_reseau", lambda: "192.0.2.1")
    monkeypatch.setattr(serveur.Page, "acces", None)
    monkeypatch.setattr(serveur.atexit, "register", lambda *_: None)
    monkeypatch.setattr(sys, "argv", ["serveur", "--sans-navigateur", *options])
    assert serveur.main() == 0 and vus == [(ip, serveur.PORT) for ip in ecoutes]
    sortie = capsys.readouterr().out
    assert bool(serveur.Page.acces) == bool(options) == ("Code d'accès" in sortie)
    if options:
        assert serveur.Page.acces.code in sortie and f"http://192.0.2.1:{serveur.PORT}/" in sortie


def test_adresse_publique_jamais_ecoutee(monkeypatch):
    class Prise:
        def __init__(self, *_):
            pass

        __enter__ = lambda self: self
        __exit__ = lambda self, *_: None
        connect = lambda self, _: None
        getsockname = lambda self: (ip, 0)

    monkeypatch.setattr(serveur.socket, "socket", Prise)
    for ip, attendu in (("192.168.1.20", "192.168.1.20"), ("8.8.8.8", None), ("127.0.0.1", None), ("0.0.0.0", None)):
        assert serveur.adresse_reseau() == attendu


def test_supprimer_discussion_securite_et_nettoyage(salle_reseau, monkeypatch, tmp_path):
    demander, acces, _, _ = salle_reseau
    statut, _, entetes = demander("/code", f"code={acces.code}".encode())
    assert statut == 303
    bon = {"Cookie": entetes["Set-Cookie"].split(";")[0], "X-Jeton": serveur.Page.jeton}
    reunions = tmp_path / "reunions"
    reunions.mkdir()
    monkeypatch.setattr(serveur, "REUNIONS", reunions)
    monkeypatch.setattr(journal, "REUNIONS", reunions)
    carnet = tmp_path / "carnet.jsonl"
    carnet.write_text('{"ok": true}\n', encoding="utf-8")
    cible, autre = reunions / "20260101-000001", reunions / "20260102-000002"
    for d in (cible, autre):
        d.mkdir()
        (d / "question.json").write_text('{"question":"Q"}', encoding="utf-8")
        (d / "radar.json").write_text('{"appels":[]}', encoding="utf-8")
        (d / "verdict.json").write_text('{"nom":"Test","verdict":"acheter"}', encoding="utf-8")
    # Mauvais jeton refusé
    assert demander("/supprimer", b'{"id":"20260101-000001"}', **{**bon, "X-Jeton": "faux"})[0] == 403
    # IDs piégés refusés
    for mauvais in ("..", "../x", "", 20260101):
        assert demander("/supprimer", json.dumps({"id": mauvais}).encode(), **bon)[0] == 400
    # Réunion en cours refusée
    monkeypatch.setattr(serveur.Page.salle, "en_cours", lambda: "20260101-000001")
    assert demander("/supprimer", b'{"id":"20260101-000001"}', **bon)[0] == 400
    assert cible.exists()
    monkeypatch.setattr(serveur.Page.salle, "en_cours", lambda: None)
    # Question Radar en cours refusée
    assert serveur.suite.VERROU.acquire(blocking=False)
    try:
        assert demander("/supprimer", b'{"id":"20260101-000001"}', **bon)[0] == 400
        assert cible.exists()
    finally:
        serveur.suite.VERROU.release()
    # Suppression réussie, autre réunion et carnet intacts
    assert demander("/supprimer", b'{"id":"20260101-000001"}', **bon)[0] == 200
    assert not cible.exists() and autre.exists() and carnet.read_text(encoding="utf-8") == '{"ok": true}\n'
    # Dossier absent
    assert demander("/supprimer", b'{"id":"20260101-000001"}', **bon)[0] == 400
    # Reste .efface- invisible dans les listes et nettoyé au démarrage
    reste = reunions / ".efface-20260103-000003"
    reste.mkdir()
    (reste / "question.json").write_text('{"question":"Reste"}', encoding="utf-8")
    (reste / "radar.json").write_text('{"appels":[]}', encoding="utf-8")
    (reste / "verdict.json").write_text('{"nom":"Reste","verdict":"acheter"}', encoding="utf-8")
    assert [r["id"] for r in journal.passees()] == ["20260102-000002"]
    assert [r["id"] for r in serveur.suite.discussions(reunions)] == ["20260102-000002"]
    serveur.nettoyer_effaces()
    assert not reste.exists() and autre.exists()
