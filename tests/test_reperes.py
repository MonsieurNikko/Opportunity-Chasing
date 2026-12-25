"""Tests hors ligne des cours de marché de Radar : aucun réseau, yfinance remplacé."""

import sys
import threading
import time
import types
from datetime import datetime, timezone

import pandas as pd

from backend.outils import reperes as rp


def _dates(n, fin="2026-12-24"):
    return pd.date_range(end=fin, periods=n, freq="B")


def test_phrase_cours_avec_variations():
    serie = pd.Series([85.0, 88.0, 90.0, 91.0, 92.5, 93.94, 90.65], index=_dates(7))
    assert rp.phrase("Pétrole Brent", "dollars le baril", serie) == (
        "Pétrole Brent : 90,65 dollars le baril le 2026-12-24, -3,5 % sur une séance, +3,0 % sur cinq séances.")


def test_phrase_taux_en_points_sans_cinq_seances():
    serie = pd.Series([4.20, 4.25], index=_dates(2, "2026-12-24"))
    assert rp.phrase("Taux américain à 10 ans", "%", serie) == (
        "Taux américain à 10 ans : 4,25 % le 2026-12-24, +0,05 point sur une séance.")


def test_phrase_serie_trop_courte_ou_nan():
    assert rp.phrase("Or", "dollars l'once", pd.Series([2000.0], index=_dates(1))) is None
    assert rp.phrase("Or", "dollars l'once", pd.Series([float("nan"), 2000.0], index=_dates(2))) is None
    assert rp.phrase("Or", "dollars l'once", pd.Series([float("nan"), 2000.0, 2010.0], index=_dates(3))) is not None


def test_mouvements_fonds_ecartes_tri_et_malformees():
    quotes = [
        {"symbol": "SPY", "shortName": "SPDR", "quoteType": "ETF", "regularMarketPrice": 1.0,
         "regularMarketChangePercent": 9.0, "regularMarketTime": 1797000000},
        {"symbol": "AAA", "shortName": "Alpha", "quoteType": "EQUITY", "regularMarketPrice": 10.0,
         "regularMarketChangePercent": -2.0, "regularMarketTime": 1797000000},
        {"symbol": "NVDA", "shortName": "NVIDIA Corporation", "quoteType": "EQUITY", "regularMarketPrice": 5.0,
         "regularMarketChangePercent": 4.1, "regularMarketTime": 1797000000},
        {"symbol": "BAD", "shortName": "Nan", "quoteType": "EQUITY", "regularMarketPrice": float("nan"),
         "regularMarketChangePercent": 8.0, "regularMarketTime": 1797000000},
        "pas un dict",
        {"symbol": "KEY", "quoteType": "EQUITY"},
    ]
    resultat = rp.mouvements(quotes)
    assert [r["quoi"].split(" : ")[0] for r in resultat] == ["NVIDIA Corporation (NVDA)", "Alpha (AAA)"]
    assert resultat[0]["quoi"].startswith("NVIDIA Corporation (NVDA) : +4,1 % sur la séance du ")
    assert resultat[0]["url"] == "https://finance.yahoo.com/quote/NVDA"
    assert resultat[0]["date"] == resultat[0]["quoi"].split("du ")[1][:10]


def test_reperes_download_en_panne_screener_fonctionne(monkeypatch):
    def download(*args, **kwargs):
        raise TimeoutError("trop lent")

    def screen(nom, count):
        assert nom == "most_actives"
        return {"quotes": [{"symbol": "NVDA", "shortName": "NVIDIA Corporation", "quoteType": "EQUITY",
                            "regularMarketPrice": 5.0, "regularMarketChangePercent": 4.1,
                            "regularMarketTime": 1797000000}]}

    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(download=download, screen=screen))
    elements, erreurs = rp.reperes()
    assert erreurs == ["Cours de marché : TimeoutError"]
    assert len(elements) == 1 and elements[0]["quoi"].startswith("NVIDIA Corporation (NVDA)")


def test_reperes_signale_les_absents_et_les_contrats_a_terme(monkeypatch):
    cours = pd.DataFrame({"BZ=F": [90.0, 88.0], "^GSPC": [7000.0, 7070.0], "^HSI": [float("nan")] * 2}, index=_dates(2))
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(
        download=lambda *a, **k: {"Close": cours}, screen=lambda *a, **k: {"quotes": []}))
    elements, erreurs = rp.reperes()
    assert ["Contrat à terme" in e["quoi"] for e in elements] == [True, False]
    assert len(erreurs) == 2 and "Hang Seng" in erreurs[0] and "Nikkei" in erreurs[0] and "S&P" not in erreurs[0]


def test_valeurs_absurdes_ignorees():
    serie = pd.Series([0.0, float("inf"), 90.0, 99.0], index=_dates(4))
    assert "+10,0 % sur une séance" in rp.phrase("Or", "dollars l'once", serie)
    assert rp.phrase("Or", "dollars l'once", pd.Series([0.0, 90.0], index=_dates(2))) is None


def test_une_action_malformee_ne_cache_pas_les_autres_et_la_panne_est_signalee(monkeypatch):
    bonne = {"symbol": "NVDA", "shortName": "NVIDIA", "quoteType": "EQUITY", "regularMarketPrice": 5.0,
             "regularMarketChangePercent": 4.1, "regularMarketTime": 1797000000}
    sans = {k: v for k, v in bonne.items() if k != "symbol"}
    assert len(rp.mouvements([sans, {**bonne, "symbol": 3}, {**bonne, "symbol": "A</x>"}, {**bonne, "shortName": 4}, bonne])) == 1

    def panne(*args, **kwargs):
        raise OSError("panne")
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(download=panne, screen=panne))
    assert rp.reperes() == ([], ["Cours de marché : OSError", "Actions les plus échangées : OSError"])


def test_un_symbole_oublie_par_yahoo_est_redemande_une_fois(monkeypatch):
    demandes = []

    def download(symboles, **options):
        demandes.append(symboles)
        return {"Close": pd.DataFrame({s: [100.0, 101.0]
                                       if s != "^HSI" or len(demandes) > 1 else [float("nan")] * 2 for s in symboles},
                                      index=_dates(2))}
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(download=download, screen=lambda *a, **k: {"quotes": []}))
    elements, erreurs = rp.reperes()
    assert len(elements) == 12 and demandes[1:] == [["^HSI"]]
    assert erreurs == ["Actions les plus échangées : aucune exploitable"]


def test_echec_de_la_deuxieme_chance_garde_les_autres_cours(monkeypatch):
    def download(symboles, **options):
        if len(symboles) == 1:
            raise OSError("panne")
        return {"Close": pd.DataFrame({s: [100.0, 101.0] for s in symboles if s != "^HSI"}, index=_dates(2))}
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(download=download, screen=lambda *a, **k: {"quotes": []}))
    elements, erreurs = rp.reperes()
    assert len(elements) == 11 and erreurs[0] == "Cours de marché absents : Hang Seng (Hong Kong)"


def _faux_yfinance(monkeypatch, infos):
    class Ticker:
        def __init__(self, symbole):
            if isinstance(infos[symbole], Exception):
                raise infos[symbole]
            self.info = infos[symbole]
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=Ticker))


def _info(nom, **champs):
    return {"longName": nom, "quoteType": "EQUITY", "currency": "EUR", "currentPrice": 10.0, **champs}


def test_completer_retire_les_symboles_d_une_autre_entreprise(monkeypatch):
    _faux_yfinance(monkeypatch, {
        "SAN": _info("Banco Santander, S.A.", shortName="Santander"),
        "XOM": _info("Exxon Mobil Corporation"),
        "GOOGL": _info("Alphabet Inc."),
        "TTE.PA": _info("TotalEnergies SE"),
        "SPY": _info("SPDR S&P 500 ETF Trust", quoteType="ETF"),
    })
    pistes = [dict(entreprise=e, ticker=t) for e, t in [
        ("Sanofi", "SAN"), ("ExxonMobil", "XOM"), ("Alphabet (Google)", "GOOGL"),
        ("Total Energies", "TTE.PA"), ("Fonds S&P", "SPY")]]
    gardees, retirees = rp.completer(pistes)
    assert [p["entreprise"] for p in gardees] == ["ExxonMobil", "Alphabet (Google)", "Total Energies"]
    assert retirees == ["Sanofi", "Fonds S&P"]


def test_completer_chiffres_valides_seulement(monkeypatch):
    futur = int(time.time()) + 30 * 86400
    _faux_yfinance(monkeypatch, {
        "AAA": _info("Alpha", currentPrice=float("nan"), regularMarketPrice=12.5, forwardPE=-3.0,
                     **{"52WeekChange": 0.25}, earningsTimestampStart=futur, isEarningsDateEstimate=False),
        "BBB": _info("Beta", forwardPE=float("nan"), earningsTimestamp=1600000000, **{"52WeekChange": None}),
    })
    gardees, retirees = rp.completer([dict(entreprise="Alpha", ticker="AAA"), dict(entreprise="Beta", ticker="BBB")])
    aujourdhui = datetime.now(timezone.utc).date().isoformat()
    assert retirees == []
    assert gardees[0]["chiffres"] == {
        "prix": 12.5, "devise": "EUR", "variation_1an_pct": 25.0,
        "resultats": datetime.fromtimestamp(futur, timezone.utc).date().isoformat(), "resultats_estimes": False,
        "source": "https://finance.yahoo.com/quote/AAA", "date": aujourdhui}
    assert gardees[1]["chiffres"] == {
        "prix": 10.0, "devise": "EUR", "source": "https://finance.yahoo.com/quote/BBB", "date": aujourdhui}


def test_completer_panne_garde_la_piste_sans_chiffres(monkeypatch):
    _faux_yfinance(monkeypatch, {"AAA": OSError("panne")})
    assert rp.completer([dict(entreprise="Alpha", ticker="AAA")]) == ([dict(entreprise="Alpha", ticker="AAA")], [])


def test_completer_delai_depasse_garde_les_pistes(monkeypatch):
    bloque = threading.Event()

    class Ticker:
        def __init__(self, symbole):
            if symbole == "LENT":
                bloque.wait(30)
            self.info = _info("Nom")

    monkeypatch.setattr(rp, "DELAI_COMPLETION", 0.2)
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=Ticker))
    try:
        gardees, retirees = rp.completer([dict(entreprise="Nom", ticker="OK"), dict(entreprise="Nom", ticker="LENT")])
    finally:
        bloque.set()
    assert retirees == [] and [("chiffres" in p) for p in gardees] == [True, False]


def test_nom_de_la_piste_et_nom_yahoo():
    from backend.outils.reperes import _concorde
    pour = [("ExxonMobil", "Exxon Mobil Corporation"), ("Alphabet (Google)", "Alphabet Inc."), ("AMD", "Advanced Micro Devices, Inc."),
            ("Total Energies", "TotalEnergies SE"), ("LVMH", "LVMH Moët Hennessy - Louis Vuitton"), ("Disney", "The Walt Disney Company"),
            ("TSMC", "Taiwan Semiconductor Manufacturing Company Limited"), ("Arm", "Arm Holdings plc")]
    contre = [("Sanofi", "Banco Santander, S.A."), ("First Energy", "Devon Energy Corporation"), ("Arm", "Teva Pharmaceutical Industries"),
              ("ON", "Exxon Mobil Corporation"), ("GE", "Orange S.A."), ("Vertex Pharmaceuticals", "Teva Pharmaceuticals")]
    assert [n for n in pour if not _concorde(*n)] == []
    assert [n for n in contre if _concorde(*n)] == []


def test_prix_de_londres_en_livres():
    from datetime import date
    from backend.outils.reperes import _chiffres
    c = _chiffres("BA.L", {"currentPrice": 2163.0, "currency": "GBp"}, date(2026, 12, 24))
    assert (c["prix"], c["devise"]) == (21.63, "GBP")


def test_objectif_analystes_et_nombre_minimum_davis():
    from datetime import date
    from backend.outils.reperes import _chiffres
    info = {"currentPrice": 100, "targetMedianPrice": 155.73, "numberOfAnalystOpinions": 19, "currency": "USD"}
    c = _chiffres("EXM", info, date(2026, 12, 24))
    assert (c["objectif_analystes"], c["nb_analystes"], c["ecart_objectif_pct"]) == (155.73, 19, 55.7)
    for avis in (2, 2.5):
        c = _chiffres("EXM", {**info, "numberOfAnalystOpinions": avis}, date(2026, 12, 24))
        assert not {"objectif_analystes", "nb_analystes", "ecart_objectif_pct"} & c.keys()
    c = _chiffres("BA.L", {"currentPrice": 2000, "targetMedianPrice": 2500, "numberOfAnalystOpinions": 3, "currency": "GBp"}, date(2026, 12, 24))
    assert (c["objectif_analystes"], c["ecart_objectif_pct"]) == (25.0, 25.0)
