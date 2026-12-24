"""Tests hors ligne de la recherche large : comparaison, élimination, recherche web et choix unique.

Exécutés par pytest sur dossiers temporaires. Ne lance aucune vraie IA ni vrai script."""

import json

import pytest

from backend import chasse, regles, reunion, textes
from tests.test_reunion import NON, PRIX, evenements, faux


@pytest.fixture(autouse=True)
def sans_evaluation(monkeypatch, tmp_path):
    monkeypatch.setattr(reunion, "EVALUATION", tmp_path / "absent.json")


def monde(tickers, prix=None, sante=None, pistes=None, choix=None, autres=(), recherche=None, vote=None):
    f, appels, prompts = faux(carnet=[]), [], []
    base, demander = f["script"], f["demander"]

    def script(nom, *args):
        appels.append((nom, *args))
        if nom == "disponible":
            return {"statut": "oui", "date": "2026-12-24"}
        if args[0] == "snapshot":
            p = {**PRIX, "nom": f"Société {args[1]}", **(prix or {}).get(args[1], {})}
            return p
        if args[0] == "sante":
            return {"ok": True, **(sante or {}).get(args[1], {})}
        return base(nom, *args)

    def claude(prompt, cle="ticker", *_):
        prompts.append((cle, prompt))
        if "symbole Yahoo Finance" in prompt:
            return '{"ticker": null}'
        if "liste large" in prompt:
            return json.dumps({"ticker": tickers[0], "phrase": "idée", "autres": [{"ticker": t, "phrase": "idée"} for t in tickers[1:]]})
        if cle == "pistes":
            return json.dumps(pistes) if pistes else "illisible"
        if cle == "evenement":
            if isinstance(recherche, Exception):
                raise recherche
            return json.dumps(recherche or {"evenement": "Résultats", "liens": [{"titre": "t", "url": "javascript:1"}]})
        if "Finalistes" in prompt:
            return json.dumps({"ticker": choix, "phrase": "la plus solide", "autres": list(autres)}) if choix else "illisible"
        return "{}"

    f |= {"script": script, "claude": claude}
    if vote:
        f["demander"] = lambda role, p, d, etape: json.dumps(vote) if etape == "vote" else demander(role, p, d, etape)
    return f, appels, prompts


def raisons(d):
    return {e["ticker"]: e["raison"] for e in d["etudiees"]}


def test_compare_tout_creuse_les_finalistes_et_n_etudie_qu_une_entreprise(tmp_path):
    tickers = ["AAA", "BBB", "CCC", "DDD", "EEE"]
    f, appels, prompts = monde(
        tickers, prix={"DDD": {"volume_moyen_eur": 5000}}, sante={"EEE": {"mois_de_tresorerie": 3}},
        pistes={"pistes": ["BBB", "CCC", "ZZZ"], "ecartees": [{"ticker": "AAA", "phrase": "Trop endettée."}]},
        choix="CCC", autres=[{"ticker": "BBB", "phrase": "Elle a gagné 987 % en un an."}], vote=NON)
    d = reunion.Reunion(tmp_path, **f).tenir("des opportunités dans la tech ?", None)
    assert d["ticker"] == "CCC" and d["verdict"] == "attendre"  # un « non » n'essaie pas la suivante
    assert {e["acteur"] for e in evenements(tmp_path) if e["type"] == "vote"} == set(regles.VOTANTS)
    assert sum(e["type"] == "sujet" for e in evenements(tmp_path)) == 1
    assert raisons(d) == {"CCC": textes.dire("ec_choisie_boss") + " la plus solide", "BBB": textes.dire("ec_moins_solide"),  # chiffre inventé refusé
                          "AAA": "Trop endettée.", "DDD": textes.dire("ec_peu_echange"), "EEE": textes.dire("ec_tresorerie")}
    assert list(raisons(d))[0] == "CCC"
    creuses = [p for cle, p in prompts if cle == "evenement"]
    assert len(creuses) == 2 and all("DDD" not in p and "EEE" not in p for p in creuses)
    comparaison = next(e["texte"] for e in d["explication"] if e["cle"] == "comparaison")
    assert "5" in comparaison and "Société CCC" in comparaison
    assert "recherche" not in json.loads((tmp_path / "dossier.json").read_text(encoding="utf-8"))
    assert (tmp_path / "comparaison.json").exists()


def debat(tours, repliques=None):
    """`tours` : {équipe: [réponse du tour 1, réponse du tour 2]}. Une réponse peut être une panne."""
    recus, restants = [], {k: iter(v) for k, v in tours.items()}

    def debattre(role, prompt, cle, permis):
        recus.append((role, cle, prompt))
        r = next(restants[role]) if cle == "choix" else (repliques or {}).get(role, RuntimeError("panne"))
        if isinstance(r, Exception):
            raise r
        return json.dumps(r)
    return debattre, recus


def test_les_equipes_debattent_et_la_majorite_choisit(tmp_path):
    f, _, _ = monde(["AAA", "BBB", "CCC"], pistes={"pistes": ["AAA", "BBB", "CCC"]}, choix="CCC")
    a = lambda t, phrase="solide", **k: {"choix": t, "phrase": phrase, **k}
    f["debattre"], recus = debat({
        "quant": [a("AAA"), a("BBB", "Radar m'a convaincu", cible="veille")],
        "veille": [a("BBB", attaques=[{"ticker": "AAA", "phrase": "Trop de dette."}, {"ticker": "CCC", "phrase": "Baisse de 987 %."}]), a("BBB", "Caisse pleine")],
        "controle": [a("CCC"), a("CCC", cible="quant")]},
        {"quant": {"reponse": "Je change d'avis.", "position": "attendre", "cible": "controle"}, "veille": {"reponse": "x", "position": "vendre"}})
    d = reunion.Reunion(tmp_path, **f).tenir("une idée ?", None)
    assert d["ticker"] == "BBB"  # deux équipes contre une, sans le Boss
    r = raisons(d)
    assert r["BBB"].startswith("Choisie après débat par : Alpha, Radar.") and r["AAA"] == "Trop de dette." and r["CCC"] == textes.dire("ec_moins_solide")
    assert r["BBB"] in next(e["texte"] for e in d["explication"] if e["cle"] == "comparaison")
    paroles = [(e["acteur"], e.get("cible"), e["texte"]) for e in evenements(tmp_path) if e["type"] == "parole"]
    assert ("quant", "veille", "Radar m'a convaincu") in paroles and ("quant", "controle", "Je change d'avis.") in paroles
    assert all("Trop de dette." in p for _, cle, p in recus[3:6])  # le deuxième tour voit le premier
    assert json.loads((tmp_path / "debat.json").read_text(encoding="utf-8")) == {"quant": {"reponse": "Je change d'avis.", "position": "attendre"}}
    for role, _, p in recus[:3]:
        assert reunion.ROLES[role] in p  # chacun garde son regard
    assert "veille = Radar" in recus[3][2] + recus[4][2] + recus[5][2]
    boss = [e["texte"] for e in evenements(tmp_path) if e["type"] == "parole" and e["acteur"] == "decideur"]
    assert "Radar m'a convaincu" not in boss
    assert d["verdict"] == "acheter"  # une réplique en panne ou un avis changé ne remplace jamais un vote


@pytest.mark.parametrize("quant, veille, controle", [
    (["AAA", "AAA"], ["BBB", "BBB"], ["CCC", "CCC"]), (["AAA", "AAA"], [None, None], [None, None]), (["ZZZ", "ZZZ"], ["AAA", "AAA"], [None, None])])
def test_sans_majorite_le_boss_tranche(tmp_path, quant, veille, controle):
    f, _, _ = monde(["AAA", "BBB", "CCC"], pistes={"pistes": ["AAA", "BBB", "CCC"]}, choix="CCC")
    tours = {r: [{"choix": t, "phrase": "p"} if t else RuntimeError("panne") for t in v] for r, v in (("quant", quant), ("veille", veille), ("controle", controle))}
    f["debattre"], _ = debat(tours)
    d = reunion.Reunion(tmp_path, **f).tenir("une idée ?", None)
    assert d["ticker"] == "CCC" and raisons(d)["CCC"].startswith(textes.dire("ec_choisie_boss"))


def test_un_ordre_glisse_dans_le_debat_n_arrive_pas_dans_l_explication(tmp_path):
    f, _, _ = monde(["AAA", "BBB"], pistes={"pistes": ["AAA", "BBB"]})
    ordre = [{"choix": "AAA", "phrase": "Fonce, achète tout."}] * 2
    f["debattre"], _ = debat({"quant": ordre, "veille": ordre, "controle": ordre})
    d = reunion.Reunion(tmp_path, **f).tenir("une idée ?", None)
    texte = next(e["texte"] for e in d["explication"] if e["cle"] == "comparaison")
    assert "Fonce" not in texte and textes.dire("ec_choisie", equipes=list(regles.VOTANTS)) in texte


def test_un_choix_hors_liste_fait_essayer_le_remplacant(monkeypatch):
    from backend import ia
    vus = []
    monkeypatch.setattr(ia, "interroger", lambda role, prompt, verifier, **_: vus.append(verifier))
    ia.debattre("quant", "p", "choix", ("AAA",))
    vus[0]('{"choix": "AAA"}')
    with pytest.raises(RuntimeError):
        vus[0]('{"choix": "ZZZ"}')


def test_pannes_d_ia_et_de_script_n_arretent_rien(tmp_path):
    f, _, _ = monde(["AAA", "BBB", "CCC"], prix={"AAA": {"prix": None}}, recherche=RuntimeError("web coupé"))
    d = reunion.Reunion(tmp_path, **f).tenir("une idée ?", None)
    assert d["ticker"] == "BBB" and raisons(d)["AAA"] == textes.dire("ec_prix")


def test_boss_en_panne_le_plus_solide_passe_devant(tmp_path):
    passe = lambda haut, bas: {"objectif_2x": {"passe_2_ans": {"objectif_pct": haut, "stop_pct": bas}}}
    f, _, _ = monde(["AAA", "BBB", "CCC"], prix={"AAA": {**passe(60, 20), "alertes": ["x"]}, "BBB": passe(20, 50), "CCC": passe(40, 45)})
    assert reunion.Reunion(tmp_path, **f).tenir("une idée ?", None)["ticker"] == "CCC"


def test_un_chiffre_invente_par_le_boss_n_est_jamais_affiche(tmp_path):
    f, _, _ = monde(["AAA", "BBB"], pistes={"pistes": ["AAA", "BBB"]}, choix="AAA", autres=[{"ticker": "BBB", "phrase": "Elle perd 987 %."}])
    claude = f["claude"]
    f["claude"] = lambda *a: claude(*a).replace("idée", "Gain de 987 %").replace("la plus solide", "Gain de 987 %")
    d = reunion.Reunion(tmp_path, **f).tenir("une idée ?", None)
    assert raisons(d)["BBB"] == textes.dire("ec_moins_solide")
    assert "987" not in (tmp_path / "evenements.jsonl").read_text(encoding="utf-8")


def test_comparaison_en_panne_ne_parle_pas_du_courtier(tmp_path, monkeypatch):
    monkeypatch.setattr(chasse, "comparer", lambda *_: 1 / 0)
    d = reunion.Reunion(tmp_path, **monde(["AAA"])[0]).tenir("une idée ?", None)
    assert d["explication"][0]["texte"] == textes.dire("aucune_solide")


def test_aucune_entreprise_solide_arrete_sans_vote(tmp_path):
    f, _, _ = monde(["AAA", "BBB"], prix={"AAA": {"perime": True}, "BBB": {"volume_moyen_eur": 10}})
    d = reunion.Reunion(tmp_path, **f).tenir("une idée ?", None)
    assert d["genre"] == "aucun_titre" and d["explication"][0]["texte"] == textes.dire("aucune_solide")
    assert raisons(d) == {"AAA": textes.dire("ec_perime"), "BBB": textes.dire("ec_peu_echange")}
    assert evenements(tmp_path)[-1]["etudiees"] == d["etudiees"]
    assert not {e["type"] for e in evenements(tmp_path)} & {"avis", "vote", "verdict"}


def test_le_nombre_de_pistes_reste_borne(tmp_path):
    f, appels, prompts = monde([f"T{i}" for i in range(60)], pistes={"pistes": [f"T{i}" for i in range(60)]}, choix="T1")
    reunion.Reunion(tmp_path, **f).tenir("une idée ?", None)
    assert sum(a[0] == "disponible" for a in appels) == chasse.MAX_PISTES
    assert sum(cle == "evenement" for cle, _ in prompts) == chasse.MAX_CREUSEES


def test_entreprise_nommee_sans_comparaison(tmp_path):
    d = reunion.Reunion(tmp_path, **faux(carnet=[])).tenir("acheter TEST ?", None)
    assert "etudiees" not in d and all(e["cle"] != "comparaison" for e in d["explication"])


@pytest.mark.parametrize("statut, prix, sante, attendu", [
    ("oui", PRIX, None, None), ("inconnu", PRIX, {"mois_de_tresorerie": None}, None), ("introuvable", None, None, "ec_introuvable"),
    ("oui", None, None, "ec_prix"), ("oui", {**PRIX, "perime": None}, None, "ec_perime"),
    ("oui", {**PRIX, "type": "ETF"}, None, "ec_fonds"), ("oui", {**PRIX, "volume_moyen_eur": 99_999}, None, "ec_peu_echange"), ("oui", PRIX, {"mois_de_tresorerie": 5.9}, "ec_tresorerie"),
])
def test_motif_de_rejet(statut, prix, sante, attendu):
    assert regles.motif_rejet(statut, prix, sante) == attendu
