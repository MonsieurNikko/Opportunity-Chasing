"""Tests hors ligne des cours de marché de Radar : aucun réseau, yfinance remplacé."""

import sys
import types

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
