"""Tests hors ligne d'une question sans entreprise nommée : rapport de Radar, comparaison, élimination et choix unique.

Exécutés par pytest sur dossiers temporaires. Ne lance aucune vraie IA ni vrai script."""

import json

import pytest

from backend import chasse, regles, reunion, textes
from tests.test_reunion import NON, PRIX, evenements, faux, faux_radar


@pytest.fixture(autouse=True)
def sans_evaluation(monkeypatch, tmp_path):
    monkeypatch.setattr(reunion, "EVALUATION", tmp_path / "absent.json")


def monde(tickers, prix=None, sante=None, choix=None, autres=(), vote=None, **pistes):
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
        if "Finalistes" in prompt:
            return json.dumps({"ticker": choix, "phrase": "la plus solide", "autres": list(autres)}) if choix else "illisible"
        return "{}"

    f |= {"script": script, "claude": claude, "radar": faux_radar(*tickers, **pistes)}
    if vote:
        f["demander"] = lambda role, p, d, etape: json.dumps(vote) if etape == "vote" else demander(role, p, d, etape)
    return f, appels, prompts


def raisons(d):
    return {e["ticker"]: e["raison"] for e in d["etudiees"]}


def test_radar_propose_python_ecarte_et_une_seule_est_etudiee(tmp_path):
    f, appels, prompts = monde(
        ["BBB", "CCC", "DDD", "EEE"], prix={"DDD": {"volume_moyen_eur": 5000}}, sante={"EEE": {"mois_de_tresorerie": 3}},
        choix="CCC", autres=[{"ticker": "BBB", "phrase": "Elle a gagné 987 % en un an."}], vote=NON)
    d = reunion.Reunion(tmp_path, **f).tenir("des opportunités dans la tech ?", None)
    assert d["ticker"] == "CCC" and d["verdict"] == "attendre"  # un « non » n'essaie pas la suivante
    evs = evenements(tmp_path)
    assert {e["acteur"] for e in evs if e["type"] == "vote"} == set(regles.VOTANTS)
    assert sum(e["type"] == "sujet" for e in evs) == 1
    assert raisons(d) == {"CCC": textes.dire("ec_choisie_boss") + " la plus solide", "BBB": textes.dire("ec_moins_solide"),  # chiffre inventé refusé
                          "DDD": textes.dire("ec_peu_echange"), "EEE": textes.dire("ec_tresorerie")}
    assert list(raisons(d))[0] == "CCC"
    radar = next(e for e in evs if e["type"] == "radar")
    assert radar["texte"] == "Oui, à suivre." and radar["sources"] == ["https://www.x.test/f"] and [x["texte"] for x in radar["faits"]] == ["Port fermé."] and len(radar["pistes"]) == 4
    assert "note interne" not in json.dumps(radar, ensure_ascii=False)
    assert radar["n"] < min(e["n"] for e in evs if e.get("code") == "compare_entreprises")  # lisible sans attendre le vote
    assert [e["code"] for e in evs if e["acteur"] == "veille" and e["type"] == "travaille"][:2] == ["radar_collecte", "radar_web"]
    appel = next(e for e in evs if e["type"] == "appel")
    assert (appel["etape"], appel["ia"], appel["ok"], appel["entree"], appel["sortie"]) == ("recherche", "claude/opus", True, 9, 3)
    finale = next(p for _, p in prompts if "Finalistes" in p)
    assert "Port fermé." in finale and "piste BBB" in finale and "DDD" not in finale
    comparaison = next(e["texte"] for e in d["explication"] if e["cle"] == "comparaison")
    assert "4" in comparaison and "Société CCC" in comparaison
    assert "recherche" not in json.loads((tmp_path / "dossier.json").read_text(encoding="utf-8"))
    assert (tmp_path / "comparaison.json").exists() and not any(a[:2] == ("veille", "essais") for a in appels)


@pytest.mark.parametrize("radar, code", [(faux_radar(), "radar_zero"), (None, "radar_panne"), (lambda *_: 1 / 0, "radar_panne"),
                                         (lambda *_: {"faits": [], "pistes": [], "limites": []}, "radar_panne"), (lambda *_: {}, "radar_panne")])
def test_radar_sans_piste_ou_en_panne_n_invente_rien(tmp_path, radar, code):
    f, appels, _ = monde(["AAA"])
    d = reunion.Reunion(tmp_path, **{**f, "radar": radar}).tenir("une idée ?", None)
    assert d["genre"] == "aucun_titre" and d["explication"][0]["texte"] == textes.dire(code)
    evs = evenements(tmp_path)
    assert any(e["type"] == "radar" for e in evs) == (code == "radar_zero")
    assert not {e["type"] for e in evs} & {"sujet", "avis", "vote", "verdict"} and not any(a[0] == "disponible" for a in appels)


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
    f, _, _ = monde(["AAA", "BBB", "CCC"], choix="CCC")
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
    f, _, _ = monde(["AAA", "BBB", "CCC"], choix="CCC")
    tours = {r: [{"choix": t, "phrase": "p"} if t else RuntimeError("panne") for t in v] for r, v in (("quant", quant), ("veille", veille), ("controle", controle))}
    f["debattre"], _ = debat(tours)
    d = reunion.Reunion(tmp_path, **f).tenir("une idée ?", None)
    assert d["ticker"] == "CCC" and raisons(d)["CCC"].startswith(textes.dire("ec_choisie_boss"))


def test_un_ordre_glisse_dans_le_debat_n_arrive_pas_dans_l_explication(tmp_path):
    f, _, _ = monde(["AAA", "BBB"])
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
    f, _, _ = monde(["AAA", "BBB", "CCC"], prix={"AAA": {"prix": None}})
    d = reunion.Reunion(tmp_path, **f).tenir("une idée ?", None)
    assert d["ticker"] == "BBB" and raisons(d)["AAA"] == textes.dire("ec_prix")


def test_boss_en_panne_le_plus_solide_passe_devant(tmp_path):
    passe = lambda haut, bas: {"objectif_2x": {"passe_2_ans": {"objectif_pct": haut, "stop_pct": bas}}}
    f, _, _ = monde(["AAA", "BBB", "CCC"], prix={"AAA": {**passe(60, 20), "alertes": ["x"]}, "BBB": passe(20, 50), "CCC": passe(40, 45)})
    assert reunion.Reunion(tmp_path, **f).tenir("une idée ?", None)["ticker"] == "CCC"


def test_un_chiffre_invente_par_le_boss_n_est_jamais_affiche(tmp_path):
    f, _, _ = monde(["AAA", "BBB"], choix="AAA", autres=[{"ticker": "BBB", "phrase": "Elle perd 987 %."}])
    claude = f["claude"]
    f["claude"] = lambda *a: claude(*a).replace("la plus solide", "Gain de 987 %")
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


def test_les_equipes_recoivent_avis_preuves_et_relations(tmp_path):
    f, _, prompts = monde(["BBB", "CCC"], choix="CCC", vote=NON)
    base = f["radar"]

    def radar(*a):
        r = base(*a)
        r["faits"][1] |= {"titre": "Port", "preuve": "non_confirme"}
        r["appels"].insert(0, {"modele": "sonnet", "input_tokens": 100, "output_tokens": 10})
        return r | {"avis": "Fret porteur.", "relations": [{"titre": "Eau et fret", "statut": "hypothese", "sources": ["https://x.test/r"]}],
                    "signaux": [{"titre": "S", "urls": ["https://x.test/1", "https://x.test/2"]}],
                    "monde": [{"domaine": "energie", "texte": "Le petrole monte.", "sources": ["https://x.test/m"]}],
                    "corrections": [{"sujet": "BBB", "texte": "Date ajustée.", "sources": ["https://x.test/corr"]}],
                    "investisseurs": [{"ticker": "BBB", "entreprise": "Societe BBB", "industrie": "Tech", "personnes": 3, "montant_usd": 500000,
                                       "date_operation": "2026-12-20", "date_publique": "2026-12-22", "noms": [{"nom": "Alice", "poste": "CEO", "montant_usd": 500000, "date": "2026-12-20"}],
                                       "url": "https://sec.gov/bbb"}]}
    reunion.Reunion(tmp_path, **{**f, "radar": radar}).tenir("des opportunités ?", None)
    evs = evenements(tmp_path)
    vu = next(e for e in evs if e["type"] == "radar")
    assert vu["avis"] == "Fret porteur." and vu["relations"][0]["statut"] == "hypothese" and vu["signaux"] == [{"titre": "S", "sources": ["https://x.test/1"]}]
    assert vu["monde"][0]["domaine"] == "energie" and vu["investisseurs"][0]["ticker"] == "BBB"
    assert vu["corrections"] == [{"sujet": "BBB", "texte": "Date ajustée.", "sources": ["https://x.test/corr"]}]
    appel = next(e for e in evs if e["type"] == "appel")
    assert (appel["ia"], appel["entree"], appel["sortie"]) == ("claude/opus", 109, 13)
    finale = next(p for _, p in prompts if "Finalistes" in p)
    assert all(x in finale for x in ("Fret porteur.", "Eau et fret", "non_confirme", "Le petrole monte.", "Date ajustée.", "achats_dirigeants", "500000"))
    assert "https://x.test/m" not in finale and "https://sec.gov/bbb" not in finale and "https://x.test/corr" not in finale


def test_avis_radar_long_en_plusieurs_phrases_arrive_entier(tmp_path):
    phrases = [
        "La demande en énergie électrique accélère fortement dans tous les centres de données.",
        "Les réseaux de transport haute tension manquent déjà de transformateurs pour suivre.",
        "Les carnets de commandes des fabricants européens couvrent plus de trois années entières.",
        "Les marges restent protégées tant que les délais de livraison demeurent aussi tendus.",
        "Le risque principal reste un report des projets."
    ]
    avis = " ".join(phrases)
    assert len(avis) == 395
    f, _, prompts = monde(["BBB", "CCC"], choix="CCC", vote=NON)
    base = f["radar"]
    f["radar"] = lambda *a: base(*a) | {"avis": avis}
    reunion.Reunion(tmp_path, **f).tenir("des opportunités ?", None)
    finale = next(p for _, p in prompts if "Finalistes" in p)
    assert all(p in finale for p in phrases)


@pytest.mark.parametrize("inv, attendu", [
    ({"lignes": [{"ticker": "AAA"}], "sources_en_erreur": [], "date_liste": "AUJ"}, ""),
    ({"lignes": [{"ticker": "AAA"}], "sources_en_erreur": ["OpenInsider : lent"], "date_liste": "2026-12-20"},
     "La source des achats de dirigeants est en panne : liste du 2026-12-20."),
    ({"lignes": [], "sources_en_erreur": ["OpenInsider : lent"], "date_liste": ""},
     "La source des achats de dirigeants est en panne : on ne sait pas s'il y en a eu."),
    ({"lignes": [], "sources_en_erreur": [], "date_liste": ""}, ""),
])
def test_radar_reel_passe_la_note_investisseurs(monkeypatch, inv, attendu):
    from datetime import date
    from backend import radar
    from backend.outils import collecte as large, investisseurs

    inv = {**inv, "date_liste": date.today().isoformat() if inv["date_liste"] == "AUJ" else inv["date_liste"]}
    vu = {}
    monkeypatch.setattr(radar, "termes_question", lambda q: [])
    monkeypatch.setattr(investisseurs, "collecter", lambda: inv)
    monkeypatch.setattr(large, "collecter_large", lambda: {"elements": [{"titre": "S"}]})
    monkeypatch.setattr(large, "archiver", lambda el: None)
    monkeypatch.setattr(large, "choisir", lambda el: el)
    monkeypatch.setattr(radar, "reperes_seuls", lambda lue: {})
    monkeypatch.setattr(radar, "rechercher", lambda *a, **k: vu.update(k) or {"ok": True})
    chasse.radar_reel("des opportunités ?", lambda: None)
    assert vu["investisseurs_note"] == attendu
