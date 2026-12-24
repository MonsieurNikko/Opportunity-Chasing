"""Tests hors ligne de backend.outils.veille, backend.outils.carnet et backend.outils.moniteur.

Exécutés par pytest avec des fichiers temporaires et des doublures réseau.
Ne fait aucun appel externe."""

import json
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pandas as pd
import pytest

from backend.outils import carnet, marche, moniteur, veille


def faux_marche(monkeypatch, **champs):
    snap = lambda t: {"ok": True, "ticker": t, "prix": 10.0, "devise": "USD", "perime": False,
                      "date_prix": "2026-01-02", **champs}
    monkeypatch.setattr(marche, "snapshot", snap)


def cours(lignes):
    index = pd.DatetimeIndex([d for d, _, _ in lignes]).tz_localize("America/New_York")
    return pd.DataFrame({"Open": [o for _, o, _ in lignes], "Close": [c for _, _, c in lignes]}, index=index)


LE = datetime(2026, 1, 5, 15, tzinfo=timezone.utc)


def test_echappement_html_et_lien_javascript():
    news = {"articles": [{"titre": "<script>alert(1)</script>", "source": '"><img>', "date": "2026-01-01",
                          "url": "javascript:alert(1)", "theme": "<b>"},
                         {"titre": "ok", "source": "s", "date": "d", "url": 'https://x.test/"onmouseover="',
                          "theme": "t"}]}
    mal = {"titre": "<script>t</script>", "url": "javascript:x", "source": "<img>", "date": "<b>", "score": None}
    contrats = {"contrats": [{"date": "<img>", "ticker": "<img>", "entreprise": "<img>", "montant_usd": 5.0,
                              "url": "javascript:x", "description": "<script>", "agence": "<img>"}]}
    scan = {"candidats": [], "couverture": {"ecartes": {"<img>": 1}}}
    page = moniteur.rendu(scan, None, news, None, contrats, {"resultats": [mal]}, ["<erreur>"], "maintenant", 60)
    assert "<script" not in page and "<img" not in page and "<erreur>" not in page
    assert "javascript:" not in page and '"onmouseover' not in page
    assert 'href="https://x.test/&quot;' in page and "ce n'est pas un ordre d'achat" in page


@pytest.mark.parametrize("verdict,ecart,bon", [
    ("acheter", 1, True), ("acheter", 0, False), ("eviter", -1, True), ("eviter", 0, False),
    ("attendre", 5, True), ("attendre", 5.01, False), ("acheter", None, None)])
def test_notation(verdict, ecart, bon):
    assert carnet.juger(verdict, ecart) is bon


def note(titre, change, jours, aujourdhui):
    f = carnet.fenetre(titre, LE, jours, aujourdhui)
    return f and carnet.rendement(titre, change, *f, aujourdhui)


def test_pas_de_futur_ni_de_seance_en_cours():
    h = cours([("2026-01-05", 1, 1), ("2026-01-06", 100, 101), ("2026-01-12", 0, 110)])
    # entrée = ouverture du 6, pas celle du jour du conseil
    assert note(h, None, 7, date(2026, 1, 13)) == pytest.approx(10)
    # la séance d'échéance n'est pas terminée
    assert note(h, None, 7, date(2026, 1, 12)) is None
    assert note(h, None, 30, date(2026, 1, 13)) is None


def test_change_entree_et_sortie_sans_taux_posterieur():
    h = cours([("2026-01-06", 100, 100), ("2026-01-12", 100, 100)])
    # la clôture du change du 6 (2.0) est postérieure à l'ouverture : l'achat prend celle du 5
    change = cours([("2026-01-05", 0, 1.0), ("2026-01-06", 0, 2.0), ("2026-01-12", 0, 1.1), ("2026-01-13", 0, 9)])
    assert note(h, change, 7, date(2026, 1, 20)) == pytest.approx(10)


def test_monde_sur_la_fenetre_du_titre():
    # le titre ne cote pas le 6 : le Monde est aussi mesuré à partir du 7, pas du 6
    titre = cours([("2026-01-07", 100, 100), ("2026-01-12", 100, 100)])
    monde = cours([("2026-01-06", 50, 50), ("2026-01-07", 100, 100), ("2026-01-12", 100, 120)])
    f = carnet.fenetre(titre, LE, 7, date(2026, 1, 20))
    assert f == (date(2026, 1, 7), date(2026, 1, 12))
    assert carnet.rendement(monde, None, *f, date(2026, 1, 20)) == pytest.approx(20)


def test_devise_absente_erreur_listee_et_gbx(tmp_path, monkeypatch):
    monkeypatch.setattr(carnet, "CARNET", tmp_path / "c.jsonl")
    faux_marche(monkeypatch, devise=None)
    with pytest.raises(ValueError, match="devise"):
        carnet.log("AAA", "attendre", 60, "test")
    faux_marche(monkeypatch, devise="GBX")
    carnet.log("AAA", "attendre", 60, "test")
    demandes = []

    def historique(symbole, debut):
        demandes.append(symbole)
        raise ValueError("panne")

    monkeypatch.setattr(carnet, "historique", historique)
    r = carnet.score()
    assert demandes == ["GBPEUR=X"] and "AAA" in r["sources_en_erreur"][0]


def test_score_non_echu_et_ligne_illisible(tmp_path, monkeypatch):
    monkeypatch.setattr(carnet, "CARNET", tmp_path / "c.jsonl")
    faux_marche(monkeypatch)
    carnet.log("AAA", "acheter", 60, "test")
    carnet.CARNET.open("a").write("cassé")
    monkeypatch.setattr(carnet, "historique", lambda s, d: cours([("2000-01-03", 1, 1)]))
    r = carnet.score()
    assert set(r["conseils"][0]["horizons"]["7"].values()) == {None}
    assert r["conseils_echus"] == 0 and r["avertissement"] and len(r["sources_en_erreur"]) == 1


def test_achat_perime_refuse_et_ajout_seul(tmp_path, monkeypatch):
    monkeypatch.setattr(carnet, "CARNET", tmp_path / "c.jsonl")
    faux_marche(monkeypatch, perime=True)
    with pytest.raises(ValueError, match="périmé"):
        carnet.log("AAA", "acheter", 60, "test")
    assert not carnet.CARNET.exists()
    carnet.log("AAA", "attendre", 60, "un\u2028b")
    avant = carnet.CARNET.read_bytes()
    carnet.log("AAA", "eviter", 60, "deux")
    assert carnet.CARNET.read_bytes().startswith(avant)
    assert len(carnet.lire_carnet()[0]) == 2


def test_news_et_ticker():
    now = datetime(2026, 1, 5, tzinfo=timezone.utc)
    xml = b"""<rss><channel><item><title>A - X</title><source>X</source><pubDate>Sun, 04 Jan 2026 10:00:00 GMT</pubDate>
    </item><item><title>a</title><pubDate>Sat, 03 Jan 2026 10:00:00 GMT</pubDate></item>
    <item><title>vieux</title><pubDate>Thu, 01 Jan 2026 00:00:00 GMT</pubDate></item></channel></rss>"""
    assert [a["titre"] for a in veille.trier(veille.parse_rss(xml, "t", "s"), now)] == ["A"]
    q = [{"quoteType": "EQUITY", "symbol": "MRK", "longname": "Merck & Co., Inc.", "sector": "Healthcare"}]
    assert veille.choisir_ticker("Merck KGaA", q) is None
    assert veille.choisir_ticker("Merck & Co", q) == "MRK"
    assert veille.choisir_ticker("EMS", [{"quoteType": "EQUITY", "symbol": "EMSLIMITED.NS",
                                          "longname": "EMS Limited", "sector": "Industrials"}]) is None


def test_catalogue(tmp_path, monkeypatch):
    f = tmp_path / "news-catalog.server.generated.ts"
    f.write_text('import type { X } from "./x";\nexport const C: X = {"variantFeeds": {"full": {"politics": ['
                 '{"name": "A", "url": "https://a.test/rss"}, {"name": "F", "url": "file:///etc/passwd"}]},'
                 '"finance": {"crypto": [{"name": "B", "url": "https://b.test/rss"}]}}};\n', encoding="utf-8")
    assert veille.flux_du_catalogue(f) == [("geopolitique", "A", "https://a.test/rss"),
                                           ("crypto", "B", "https://b.test/rss")]


def test_catalogue_absent_et_couverture(tmp_path, monkeypatch):
    monkeypatch.setattr(veille, "CATALOGUE", tmp_path / "absent.ts")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def faux_lire(url, **k):
        if "cointelegraph" in url:
            raise OSError("panne")
        return (f'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>{url.replace("&", "&amp;")}</title>'
                f'<link href="{url.replace("&", "&amp;")}"/><updated>{now}</updated></entry></feed>').encode()

    monkeypatch.setattr(veille, "lire", faux_lire)
    r = veille.news()
    assert "catalogue World Monitor indisponible" in r["sources_en_erreur"][0]
    attendu = len(veille.SECOURS + veille.EN_PLUS)
    assert r["couverture"] == {"flux_demandes": attendu, "flux_ok": attendu - 1}
    assert len(r["articles"]) == attendu - 1 and r["articles"][0]["url"].startswith("https://")


def test_attribution_gratuite_n_est_pas_un_achat():
    assert veille.classer("Stock Award(Grant) at price 4.90 - 13.93 per share.") == "attribution"
    assert veille.classer("Conversion of Exercise of derivative security at price 1") == "exercice"
    assert veille.classer("") == "inconnu"
    table = pd.DataFrame({"Start Date": [pd.Timestamp.now()] * 2, "Insider": ["a", "b"], "Position": ["d", "d"],
                          "Text": ["Stock Award(Grant) at price 0.00 per share.", "Purchase at price 5 per share."],
                          "Shares": [1, 2], "Value": [float("nan"), 10.0]})
    liste = veille.transactions(SimpleNamespace(insider_transactions=table))
    assert [x["type"] for x in liste] == ["attribution", "achat_marche"] and liste[0]["montant"] is None


def test_ticker_contrat_achats_et_semestres():
    q = [{"quoteType": "EQUITY", "symbol": "CR", "longname": "Crane Company", "exchange": "NYQ"}]
    assert veille.ticker_contrat("CRANE & CO., INC.", q) is None
    q = [{"quoteType": "EQUITY", "symbol": "TSN", "longname": "Tyson Foods, Inc.", "exchange": "NYQ"}]
    assert veille.ticker_contrat("TYSON FOODS INC.", q) == "TSN"
    assert veille.compter_achats([{"type": "inconnu"}])["achats_sur_le_marche"] is None
    assert veille.compter_achats([{"type": "vente"}])["achats_sur_le_marche"] == 0
    assert veille.compter_achats([])["achats_sur_le_marche"] is None

    def table(dates, valeurs):
        return pd.DataFrame([valeurs], index=["Free Cash Flow"], columns=pd.to_datetime(dates))

    t = SimpleNamespace(
        quarterly_cashflow=table(["2026-06-30", "2025-12-31", "2025-06-30", "2024-12-31"], [-1.0] * 4),
        cashflow=table(["2025-12-31"], [-2.0]))
    assert veille.flux_libre(t)[0] == -2.0


def test_rss_espaces_de_noms():
    xml = b"""<rss xmlns:media="http://search.yahoo.com/mrss/" xmlns:atom="http://www.w3.org/2005/Atom"><channel><item>
    <media:title>legende</media:title><media:source>https://cdn.test/a.jpg</media:source>
    <atom:link href="https://flux.test/self"/><title>Vrai titre</title><link>https://a.test/x</link>
    <source>https://cdn.test/b.jpg</source><pubDate>Sun, 04 Jan 2026 10:00:00 GMT</pubDate></item></channel></rss>"""
    a = veille.parse_rss(xml, "t", "Journal")[0]
    assert (a["titre"], a["source"], a["url"]) == ("Vrai titre", "Journal", "https://a.test/x")


def test_noms_formes_en_fin_et_longname():
    assert veille.normaliser("AB Science") == "ab science"
    assert veille.normaliser("Co-Diagnostics, Inc.") == "co diagnostics"
    assert veille.normaliser("Eli Lilly and Company") == "eli lilly"
    assert veille.normaliser("The Haskell Company") == "haskell"
    assert veille.normaliser("Camurus AB (publ)") == veille.normaliser("Camurus AB") == "camurus"
    q = [{"quoteType": "EQUITY", "symbol": "MRK.DE", "shortname": "MERCK", "longname": "Merck KGaA",
          "sector": "Healthcare"}]
    assert veille.choisir_ticker("Merck & Co.", q) is None


def test_cellules_vides_trimestre_manquant_et_durees(monkeypatch):
    nan = float("nan")
    table = pd.DataFrame({"Start Date": [pd.Timestamp.now()], "Insider": [nan], "Position": [nan], "Text": [nan],
                          "Shares": [nan], "Value": [nan]})
    ligne = veille.transactions(SimpleNamespace(insider_transactions=table))[0]
    json.dumps(ligne, allow_nan=False)
    assert ligne["nom"] is None and ligne["texte"] is None

    dates = ["2026-09-30", "2026-06-30", "2026-03-31", "2025-12-31", "2025-09-30"]
    t = SimpleNamespace(quarterly_cashflow=pd.DataFrame([[nan, -1, -1, -1, -1]], index=["Free Cash Flow"],
                                                        columns=pd.to_datetime(dates)))  # pas d'annuel lu
    assert veille.flux_libre(t) == (-4.0, "4 derniers trimestres clos le 2026-06-30")

    horloge = iter(range(0, 1000, 15))
    monkeypatch.setattr(veille.time, "monotonic", lambda: next(horloge))

    class Goutte:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read1(self, n):
            return b"x"

    monkeypatch.setattr(veille.urllib.request, "urlopen", lambda *a, **k: Goutte())
    with pytest.raises(TimeoutError):
        veille.lire("https://a.test", timeout=20)
    monkeypatch.setattr(veille, "recherche_yahoo", lambda n: [])
    tickers, erreurs = veille.chercher_tickers(["a", "b"], lambda q, n: None, duree=20)
    assert list(tickers) == ["a"] and "1 noms non cherchés : b" in erreurs[0]


def test_un_telechargement_par_symbole_et_frais(tmp_path, monkeypatch):
    monkeypatch.setattr(carnet, "CARNET", tmp_path / "c.jsonl")
    base = {"ticker": "AAA", "verdict": "acheter", "confiance": 50, "raison": "r", "devise": "USD"}
    lignes = [{**base, "date": "2026-02-02T10:00:00+00:00"},
              {**base, "date": "2026-01-05T10:00:00+00:00", "montant": 100}]
    carnet.CARNET.write_text("".join(json.dumps(x) + "\n" for x in lignes), encoding="utf-8")
    demandes = []

    def historique(symbole, debut):
        demandes.append((symbole, debut))
        if symbole == "USDEUR=X":
            return cours([("2026-01-02", 1, 1)])
        fin = 101 if symbole == "AAA" else 100
        return cours([("2026-01-06", 100, 100), ("2026-01-12", 100, fin), ("2026-02-03", 100, 100),
                      ("2026-02-09", 100, fin)])

    monkeypatch.setattr(carnet, "historique", historique)
    sans, avec = carnet.score()["conseils"]
    assert sorted(demandes) == [(s, date(2025, 12, 26)) for s in ("AAA", "IWDA.AS", "USDEUR=X")]
    h = avec["horizons"]["7"]  # +1 % brut, 2 € de frais sur 100 € : -1 % net, donc conseil raté
    assert (h["rendement_brut_pct"], h["rendement_net_pct"], h["bon"]) == (1.0, -1.0, False)
    h = sans["horizons"]["7"]
    assert (h["rendement_pct"], h["rendement_net_pct"], h["bon"]) == (1.0, None, True)
    assert "brut" in sans["frais"] and "déduits" in avec["frais"]


@pytest.mark.parametrize("ticker,longname,requete,erreur", [
    ("OR.PA", "L'Oréal S.A.", '"L\'Oréal" stock', False), ("MRK", "Merck & Co., Inc.", '"Merck" stock', False),
    ("AI.PA", None, "AI stock", True), ("BTC-EUR", None, "BTC crypto", False)])
def test_requete_news_ticker(tmp_path, monkeypatch, ticker, longname, requete, erreur):
    import yfinance

    vues = []
    monkeypatch.setattr(veille, "CATALOGUE", tmp_path / "absent.ts")
    monkeypatch.setattr(yfinance, "Ticker", lambda t: SimpleNamespace(info={"longName": longname}))
    monkeypatch.setattr(veille, "google", lambda q: vues.append(q) or "https://x.test")
    monkeypatch.setattr(veille, "lire", lambda u: b"<rss><channel/></rss>")
    monkeypatch.setattr(veille, "yahoo_news", lambda t: [{
        "titre": "t", "source": "s", "url": "", "date": datetime.now(timezone.utc), "theme": t}])
    r = veille.news(ticker)
    assert vues == [requete]
    assert any("introuvable" in e for e in r["sources_en_erreur"]) is erreur


def lancer_cli(monkeypatch, capsys, *args):
    monkeypatch.setattr(carnet.sys, "argv", ["carnet", *args])
    monkeypatch.setattr(carnet.sys.stdout, "reconfigure", lambda **_: None, raising=False)
    carnet.main()
    return json.loads(capsys.readouterr().out)


def conseil(**champs):
    return {"date": "2026-01-05T10:00:00+00:00", "ticker": "AAA", "verdict": "acheter", "confiance": 50,
            "raison": "r", "devise": "EUR", **champs}


def ecrire_carnet(tmp_path, monkeypatch, lignes, fins=None):
    """Cours : ouverture 100 le 6, clôture du 12 selon le titre (100 par défaut)."""
    monkeypatch.setattr(carnet, "CARNET", tmp_path / "c.jsonl")
    carnet.CARNET.write_text("".join(json.dumps(x) + "\n" for x in lignes), encoding="utf-8")

    def historique(symbole, debut):
        if symbole.endswith("=X"):
            return cours([("2026-01-02", 2, 2), ("2026-01-06", 2, 2), ("2026-01-12", 2, 2.2)])
        if symbole == "PANNE":
            raise ValueError("panne")
        return cours([("2026-01-06", 100, 100), ("2026-01-12", 100, (fins or {}).get(symbole, 100))])

    monkeypatch.setattr(carnet, "historique", historique)


@pytest.mark.parametrize("jour, attendu", [("2026-03-12", "2026-03-12"), ("début mars 2026", None), ("2026-02-30", None), (None, None)])
def test_log_enregistre_candidats_votes_et_evenement(tmp_path, monkeypatch, capsys, jour, attendu):
    monkeypatch.setattr(carnet, "CARNET", tmp_path / "c.jsonl")
    faux_marche(monkeypatch)
    candidats = [{"rang": 1, "ticker": "BBB", "devise": "USD"}, {"rang": 2, "ticker": "AAA", "devise": "EUR"}]
    votes = {"quant": "oui", "veille": "non", "controle": "absent", "prevision": "absent"}
    info = {"candidats": candidats, "votes": votes, "essais": ["ESSAI"], "evenement": 'Résultats « "é" »', "evenement_date": jour,
            "evenement_type": "resultats", "source": "https://x.test/a"}
    c = lancer_cli(monkeypatch, capsys, "log", "AAA", "attendre", "--confiance=50", "--raison=r",
                   f"--reunion={json.dumps(info)}")["conseil"]
    assert (c["candidats"], c["premier"], c["retenu"], c["votes"]) == (candidats, "BBB", "AAA", votes)
    assert c["essais"] == ["ESSAI"]
    assert c["evenement"] == {"texte": info["evenement"], "type": "resultats", "date": attendu,
                              "source": "https://x.test/a", "appris_le": c["date"]}


def test_log_sans_reunion_ni_evenement(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(carnet, "CARNET", tmp_path / "c.jsonl")
    faux_marche(monkeypatch)
    assert "votes" not in carnet.log("AAA", "attendre", 60, "test")["conseil"]
    c = carnet.log("AAA", "attendre", 60, "test", reunion={"candidats": None, "votes": {}, "evenement": ""})["conseil"]
    assert (c["candidats"], c["premier"], c["evenement"]) == (None, None, None)


def test_reunion_contre_tri_apres_frais(tmp_path, monkeypatch):
    tri = [{"rang": 1, "ticker": "BBB", "devise": "USD"}]
    lignes = [conseil(montant=100, candidats=tri, premier="BBB", votes={"quant": "oui", "veille": "non", "controle": "absent"}),
              conseil(verdict="attendre", candidats=tri, premier="BBB"),
              conseil(),  # ancienne ligne : pas de comparaison, pas d'égalité inventée
              conseil(candidats="abîmé", premier="BBB")]
    ecrire_carnet(tmp_path, monkeypatch, lignes, {"AAA": 110})
    avant = carnet.CARNET.read_bytes()
    r = carnet.score()
    assert carnet.CARNET.read_bytes() == avant
    b = r["bilan"]["reunions"]["7"]
    frais_ref = marche.FRAIS_BACKTEST_AR_PCT
    # tri : BBB en USD, 100*2 -> 100*2,2 = +10 %, moins les frais
    tri_1, tri_2 = 10 - 2, 10 - frais_ref
    assert (b["nb"], b["conclusion"]) == (2, None)
    assert b["reunion_moyen_pct"] == pytest.approx((10 - 2 + 0) / 2, abs=.01)
    assert b["tri_moyen_pct"] == pytest.approx((tri_1 + tri_2) / 2, abs=.01)
    assert b["ecart_moyen_pct"] == pytest.approx((0 - tri_2) / 2, abs=.01)
    equipes = r["bilan"]["equipes"]
    assert equipes["quant"]["7"]["reunion_moyen_pct"] == 8.0
    assert equipes["veille"]["7"]["reunion_moyen_pct"] == 0
    assert equipes["controle"]["7"]["nb"] == 0


def test_premier_du_tri_en_panne_garde_la_note_du_conseil(tmp_path, monkeypatch):
    tri = [{"rang": 1, "ticker": "PANNE", "devise": "EUR"}]
    ecrire_carnet(tmp_path, monkeypatch, [conseil(candidats=tri, premier="PANNE")])
    r = carnet.score()
    assert r["conseils"][0]["horizons"]["7"]["bon"] is not None and r["bilan"]["reunions"]["7"]["nb"] == 0
    assert "PANNE" in r["sources_en_erreur"][0]


def test_pas_de_conclusion_sous_trente_cas():
    note = lambda: {"verdict": "acheter", "horizons": {}, "votes": {}, "contre_tri": {"7": (3.0, 1.0)}}
    assert carnet.SEUIL == 30
    assert carnet.comparer([note() for _ in range(29)])["reunions"]["7"]["conclusion"] is None
    b = carnet.comparer([note() for _ in range(30)])["reunions"]["7"]
    assert (b["nb"], b["conclusion"]) == (30, "reunions")
    # Même écart moyen, mais dû à quelques coups de chance : on ne tranche pas.
    chance = [{**note(), "contre_tri": {"7": (61.0 if i == 0 else 1.0, 1.0)}} for i in range(30)]
    assert carnet.comparer(chance)["reunions"]["7"] == {**b, "conclusion": "indecis"}


def test_le_bilan_donne_la_suite_de_l_evenement(tmp_path, monkeypatch):
    ev = {"texte": "Résultats", "date": "2026-01-07", "appris_le": "2026-01-05T15:00:00+00:00"}
    ecrire_carnet(tmp_path, monkeypatch, [conseil(evenement=ev), conseil(evenement={**ev, "date": None}), conseil()])
    assert ["suite_evenement" in n for n in carnet.score()["conseils"]] == [True, False, False]


@pytest.mark.parametrize("ecart, bon", [(5, True), (5.01, False)])
def test_regle_attendre(ecart, bon):
    assert carnet.juger("attendre", ecart) is bon


def test_suite_de_l_evenement_a_5_et_21_seances():
    jours = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2026-01-05", periods=12)]
    h = cours([(j, 100, 100 + i) for i, j in enumerate(jours)])
    ev = {"date": "2026-01-07", "appris_le": "2026-01-05T15:00:00+00:00"}
    # 1re séance après le 7 : le 8 ; la 5e : le 14, clôture 107
    assert carnet.suite(h, None, ev, date(2026, 1, 20)) == {"5": 7.0, "21": None}
    assert carnet.suite(h, None, ev, date(2026, 1, 14)) == {"5": None, "21": None}  # 5e séance en cours
    # événement déjà passé quand on l'apprend : on suit à partir du jour appris
    assert carnet.suite(h, None, {**ev, "date": "2025-12-01"}, date(2026, 1, 20))["5"] == 5.0
