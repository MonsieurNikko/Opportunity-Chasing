"""Tests hors ligne des calculs et filtres de backend.outils.marche.

Exécutés par pytest sans accès réseau (yfinance remplacé par des doublures).
N'interroge aucune source externe."""

from __future__ import annotations

from datetime import date
import json
import math

import pandas as pd
import pytest

from backend.outils import marche


def _faire_df(
    nb: int = 80,
    debut: str = "2025-01-01",
    prix_base: float = 100.0,
    pas: float = 0.2,
    volume: float = 1000.0,
    freq: str = "B",
) -> pd.DataFrame:
    dates = pd.date_range(debut, periods=nb, freq=freq)
    closes = [prix_base + i * pas for i in range(nb)]
    return pd.DataFrame(
        {
            "Open": [c - 0.5 for c in closes],
            "High": [c + 1.5 for c in closes],
            "Low": [c - 1.5 for c in closes],
            "Close": closes,
            "Volume": [volume] * nb,
        },
        index=dates,
    )


def test_extraire_serie_multiindex_deux_orientations() -> None:
    df1 = _faire_df(10, prix_base=50.0)
    df2 = _faire_df(10, prix_base=200.0)

    # Orientation group_by="ticker" : (Ticker, Champ)
    mi_ticker = pd.concat({"AAA": df1, "BBB": df2}, axis=1)
    ext_a = marche.extraire_serie_ticker(mi_ticker, "AAA")
    assert len(ext_a) == 10
    assert float(ext_a["Close"].iloc[0]) == pytest.approx(50.0)

    # Orientation group_by="column" : (Champ, Ticker)
    mi_col = mi_ticker.swaplevel(0, 1, axis=1)
    ext_b = marche.extraire_serie_ticker(mi_col, "BBB")
    assert len(ext_b) == 10
    assert float(ext_b["Close"].iloc[0]) == pytest.approx(200.0)


def test_extraire_serie_sans_colonne_volume() -> None:
    df = _faire_df(10).drop(columns=["Volume"])
    ext = marche.extraire_serie_ticker(df)
    assert "Volume" in ext.columns
    assert ext["Volume"].isna().all()


def test_metriques_seance_du_jour_incomplete_exclut_volume_partiel() -> None:
    df = _faire_df(40, debut="2025-01-01", volume=1000.0)
    # Avant-dernière séance clôturée : volume 3x normal
    df.iloc[-2, df.columns.get_loc("Volume")] = 3000.0
    # Dernière séance (aujourd'hui, en cours) : volume partiel très faible
    df.iloc[-1, df.columns.get_loc("Volume")] = 100.0
    today = df.index[-1].date()

    res = marche.calculer_metriques_historique(
        df,
        est_crypto=False,
        today=today,
        seance_en_cours=True,
        taux_eur=1.0,
        devise="EUR",
    )
    assert res["ok"] is True
    assert res["volume_ratio"] == pytest.approx(3.0, abs=0.01)
    assert any("incomplète" in a.lower() for a in res["alertes"])


def test_metriques_volumes_absents_sans_nan() -> None:
    df = _faire_df(40, volume=0.0)
    res = marche.calculer_metriques_historique(
        df,
        today=df.index[-1].date(),
        taux_eur=1.0,
        devise="EUR",
    )
    assert res["ok"] is True
    assert res["volume_ratio"] is None
    assert res["volume_moyen_eur"] is None
    # Vérifie que la sérialisation JSON stricte (sans NaN) passe
    json.dumps(marche._nettoyer_json(res), allow_nan=False)


def test_metriques_gbp_pence_et_perime() -> None:
    df = _faire_df(30, prix_base=500.0, pas=0.0)
    today = date(2025, 3, 15)  # > 4 jours après la fin de df
    res = marche.calculer_metriques_historique(
        df,
        today=today,
        taux_eur=1.2,
        devise="GBp",
    )
    assert res["ok"] is True
    assert res["perime"] is True
    assert res["age_jours"] > 4
    # 500 pence = 5 GBP * 1.2 EUR/GBP = 6.0 EUR
    assert res["prix_eur"] == pytest.approx(6.0, abs=0.01)


def test_metriques_crypto_365_jours() -> None:
    df = _faire_df(400, debut="2024-01-01", prix_base=100.0, pas=0.5, volume=500_000.0, freq="D")
    res_eq = marche.calculer_metriques_historique(df, est_crypto=False, today=df.index[-1].date(), taux_eur=1.0, devise="EUR")
    res_cr = marche.calculer_metriques_historique(df, est_crypto=True, today=df.index[-1].date(), taux_eur=1.0, devise="EUR")
    assert res_cr["volatilite_annuelle_pct"] is not None
    assert res_eq["volatilite_annuelle_pct"] is not None
    assert res_cr["volatilite_annuelle_pct"] != res_eq["volatilite_annuelle_pct"]
    # Volume crypto déjà en devise de cotation (pas multiplié par Close)
    assert res_cr["volume_moyen_eur"] == pytest.approx(500_000.0, abs=1.0)


def test_score_scan_malus_hausse_deja_faite() -> None:
    score_calme, raisons_calme, _ = marche.calculer_score_scan(2.5, 8.0, 1_000_000_000)
    score_envole, raisons_envole, alertes_envole = marche.calculer_score_scan(2.5, 40.0, 1_000_000_000)
    assert score_calme > score_envole
    assert any("Malus" in r for r in raisons_envole)
    assert any("25 %" in a for a in alertes_envole)
    assert len(raisons_calme) >= 2


def test_mise_plafond_perte_20_pct_reduit_la_mise() -> None:
    # ATR 14 = 12 % => stop à 2,5 * 12 % = 30 %.
    # Pour 150 € avec 1 € par ordre (2 € A/R), perte sans réduction = 150*0.30 + 2 = 47 € > 30 € (20 % de 150 €).
    # La mise doit être réduite à (30 - 2) / 0.30 = 93.33 € pour que la perte au stop soit exactement 30.00 €.
    res = marche.calculer_mise(montant=150.0, prix=100.0, atr14_pct=12.0, frais=1.0, devise="EUR", prix_eur=100.0)
    assert res["ok"] is True
    assert res["stop_pct"] == pytest.approx(30.0, abs=0.01)
    assert res["stop_prix"] == pytest.approx(70.0, abs=0.01)
    assert res["mise_eur"] == pytest.approx(93.33, abs=0.02)
    assert res["perte_au_stop_eur"] <= 0.20 * 150.0 + 0.01
    assert res["perte_au_stop_eur"] == pytest.approx(30.0, abs=0.02)
    assert res["perte_max_eur"] == pytest.approx(res["mise_eur"] + 2.0, abs=0.02)
    assert any("réduite" in a.lower() for a in res["alertes"])
    assert any("frais" in a.lower() and "2 %" in a for a in res["alertes"])
    assert any("saut de prix" in a.lower() for a in res["alertes"])


def test_mise_refuse_montant_invalide_et_prix_perime() -> None:
    assert marche.calculer_mise(0, 100.0, 3.0)["ok"] is False
    assert marche.calculer_mise(-50, 100.0, 3.0)["ok"] is False
    assert marche.calculer_mise(150, 100.0, 3.0, perime=True)["ok"] is False


def test_backtest_achat_a_louverture_suivante_sans_fuite_du_futur() -> None:
    # Construit 100 séances plates puis un signal unique au jour t=60 :
    # - Close[60] = 105 > MM50 (~100), hausse 1m = +5 % < 25 %, Volume[60] = 3000 (> 2x 1000)
    # - Gap d'ouverture au jour t+1=61 : Open[61] = 110.0 (très différent de Close[60] = 105.0)
    # - Vente 21 séances après (t=82) : Close[82] = 121.0 (+10 % exact depuis 110.0)
    df = _faire_df(100, debut="2024-01-01", prix_base=100.0, pas=0.0, volume=1000.0)
    df["Open"] = 100.0
    df["Close"] = 100.0

    t_sig = 60
    df.iloc[t_sig, df.columns.get_loc("Close")] = 105.0
    df.iloc[t_sig, df.columns.get_loc("Volume")] = 3000.0
    df.iloc[t_sig + 1, df.columns.get_loc("Open")] = 110.0
    df.iloc[t_sig + 1 + 21, df.columns.get_loc("Close")] = 121.0

    iwda = _faire_df(100, debut="2024-01-01", prix_base=100.0, pas=0.0, volume=5000.0)
    iwda["Open"] = 100.0
    iwda["Close"] = 100.0
    iwda.iloc[t_sig + 1, iwda.columns.get_loc("Open")] = 100.0
    iwda.iloc[t_sig + 1 + 21, iwda.columns.get_loc("Close")] = 102.0  # +2 %

    trades = marche.simuler_backtest_titre(df, iwda_df=iwda, horizon=21, frais_ar_pct=1.0)
    assert len(trades) == 1
    tr = trades[0]
    assert tr["date_signal"] == df.index[t_sig].date().isoformat()
    assert tr["date_entree"] == df.index[t_sig + 1].date().isoformat()
    assert tr["prix_entree"] == pytest.approx(110.0)
    assert tr["date_sortie"] == df.index[t_sig + 22].date().isoformat()
    # Rendement calculé sur Open[t+1]=110 -> Close[t+22]=121 (+10 %) moins 1 % de frais = +9 %
    # (et NON pas depuis Close[t]=105 qui donnerait +14.24 %)
    assert tr["rendement_pct"] == pytest.approx(9.0, abs=0.01)
    assert tr["monde_pct"] == pytest.approx(2.0, abs=0.01)

    agg = marche.agreger_backtest(trades)
    assert agg["nb_trades"] == 1
    assert agg["rendement_moyen_pct"] == pytest.approx(9.0, abs=0.01)
    assert agg["monde_moyen_pct"] == pytest.approx(2.0, abs=0.01)
    assert agg["ecart_moyen_pct"] == pytest.approx(7.0, abs=0.01)
    assert any("survivant" in lim.lower() for lim in agg["limites"])

    # Preuve d'absence de fuite du futur : modifier fortement les données après t_sig
    # ne change ni la date du signal ni le prix d'entrée à t_sig+1
    df_futur = df.copy()
    df_futur.iloc[t_sig + 2 :, df_futur.columns.get_loc("Close")] = 50.0
    df_futur.iloc[t_sig + 2 :, df_futur.columns.get_loc("Volume")] = 999999.0
    trades_futur = marche.simuler_backtest_titre(df_futur, iwda_df=iwda, horizon=21, frais_ar_pct=1.0)
    assert len(trades_futur) == 1
    assert trades_futur[0]["date_signal"] == tr["date_signal"]
    assert trades_futur[0]["prix_entree"] == tr["prix_entree"]


def test_nettoyer_json_remplace_nan_et_inf() -> None:
    sale = {"a": float("nan"), "b": float("inf"), "c": -float("inf"), "d": [1.5, math.nan]}
    propre = marche._nettoyer_json(sale)
    assert propre == {"a": None, "b": None, "c": None, "d": [1.5, None]}
    json.dumps(propre, allow_nan=False)


def test_snapshot_et_scan_sans_exception_hors_ligne(monkeypatch: pytest.MonkeyPatch) -> None:
    assert marche.snapshot("")["ok"] is False

    def _boom(*args, **kwargs):
        raise RuntimeError("panne réseau simulée")

    monkeypatch.setattr(marche.yf, "Ticker", _boom)
    res_snap = marche.snapshot("NVDA")
    assert res_snap["ok"] is False
    assert "erreur" in res_snap

    monkeypatch.setattr(marche.yf, "screen", _boom)
    res_scan = marche.scan(limite=5)
    assert res_scan["ok"] is False
    assert len(res_scan["sources_en_erreur"]) > 0
    assert res_scan["couverture"]["recus"] == 0


def test_snapshot_variation_annuelle_yahoo_sans_dividendes(monkeypatch):
    df = _faire_df(300)

    class Ticker:
        info = {"currency": "EUR", "quoteType": "EQUITY", "52WeekChange": 0.42114723}

        def history(self, **options):
            assert options["auto_adjust"] is True
            return df

    monkeypatch.setattr(marche.yf, "Ticker", lambda _: Ticker())
    snapshot = marche.snapshot("TTE.PA")
    assert snapshot["ok"]
    assert snapshot["rendement_12m_pct"] == 42.11
    metriques = marche.calculer_metriques_historique(df, taux_eur=1.0, devise="EUR")
    assert snapshot["volatilite_annuelle_pct"] == metriques["volatilite_annuelle_pct"]
    assert snapshot["drawdown_max_1a_pct"] == metriques["drawdown_max_1a_pct"]
    Ticker.info["52WeekChange"] = float("nan")
    assert marche.snapshot("TTE.PA")["rendement_12m_pct"] is None


def test_snapshot_crypto_sans_variation_yahoo_reprend_historique(monkeypatch):
    df = _faire_df(400)

    class Ticker:
        info = {"currency": "USD", "quoteType": "CRYPTOCURRENCY"}

        def history(self, **options):
            return df

    monkeypatch.setattr(marche.yf, "Ticker", lambda _: Ticker())
    resultat = marche.snapshot("BTC-USD")
    attendu = marche.calculer_metriques_historique(df, est_crypto=True)["rendement_12m_pct"]
    assert resultat["rendement_12m_pct"] == attendu


def test_metriques_derniere_barre_conservee_avant_ouverture() -> None:
    df = _faire_df(40, debut="2025-01-01", volume=1000.0)
    df.iloc[-1, df.columns.get_loc("Volume")] = 2500.0
    date_derniere = df.index[-1].date()

    # Avant l'ouverture (seance_en_cours=False) même si date == today : dernière barre conservée
    res_pre = marche.calculer_metriques_historique(
        df, est_crypto=False, today=date_derniere, seance_en_cours=False, taux_eur=1.0, devise="EUR"
    )
    assert res_pre["volume_ratio"] == pytest.approx(2.5, abs=0.01)
    assert not any("incomplète" in a.lower() for a in res_pre["alertes"])

    # Séance ouverte mais dernière barre datant d'hier (date_prix < today) : dernière barre conservée
    lendemain = date.fromordinal(date_derniere.toordinal() + 1)
    res_veille = marche.calculer_metriques_historique(
        df, est_crypto=False, today=lendemain, seance_en_cours=True, taux_eur=1.0, devise="EUR"
    )
    assert res_veille["volume_ratio"] == pytest.approx(2.5, abs=0.01)
    assert not any("incomplète" in a.lower() for a in res_veille["alertes"])


def test_scan_pagination_complete_et_erreur_page() -> None:
    appels: list[dict[str, object]] = []

    def faux_screen(requete, **kwargs):
        appels.append(kwargs)
        off = kwargs.get("offset", 0)
        sz = kwargs.get("size", 250)
        if off == 0:
            return {"total": 5, "quotes": [{"symbol": f"T{i}"} for i in range(sz)]}
        if off == 2:
            return {"total": 5, "quotes": [{"symbol": f"T{i}"} for i in range(2, 4)]}
        return {"total": 5, "quotes": [{"symbol": "T4"}]}

    quotes, total, erreurs = marche.paginer_screener(
        "eq_test", object(), fetch_fn=faux_screen, taille_page=2
    )
    assert total == 5
    assert [q["symbol"] for q in quotes] == ["T0", "T1", "T2", "T3", "T4"]
    assert erreurs == []
    assert appels == [{"size": 2, "offset": 0}, {"size": 2, "offset": 2}, {"size": 2, "offset": 4}]

    # Page 2 en échec : garde la page 1 et signale l'erreur
    def faux_screen_panne(requete, **kwargs):
        if kwargs.get("offset", 0) == 0:
            return {"total": 4, "quotes": [{"symbol": "A"}, {"symbol": "B"}]}
        raise RuntimeError("timeout page 2")

    q2, tot2, err2 = marche.paginer_screener(
        "eq_panne", object(), fetch_fn=faux_screen_panne, taille_page=2
    )
    assert [q["symbol"] for q in q2] == ["A", "B"]
    assert tot2 == 4
    assert len(err2) == 1 and "offset=2" in err2[0]


def test_scan_dedoublonnage_garde_cotation_la_plus_liquide() -> None:
    quotes = [
        {
            "symbol": "ACME.F",
            "longName": "Acme Bio Inc.",
            "currency": "EUR",
            "marketCap": 1_000_000_000,
            "regularMarketPrice": 10.0,
            "averageDailyVolume3Month": 5_000,
            "secteur_resolu": "Healthcare",
        },
        {
            "symbol": "ACME",
            "longName": "Acme Bio Incorporated",
            "currency": "USD",
            "marketCap": 1_000_000_000,
            "regularMarketPrice": 11.0,
            "averageDailyVolume3Month": 500_000,
            "secteur_resolu": None,
        },
        {
            "symbol": "ACME.SG",
            "longName": "Acme Bio",
            "currency": "EUR",
            "marketCap": 1_000_000_000,
            "regularMarketPrice": 10.0,
            "averageDailyVolume3Month": 1_000,
            "secteur_resolu": "Healthcare",
        },
    ]
    uniques, ecartes = marche.filtrer_et_dedoublonner_quotes(quotes, {"EUR": 1.0, "USD": 0.9})
    assert len(uniques) == 1
    assert uniques[0]["symbol"] == "ACME"
    assert uniques[0]["secteur_resolu"] == "Healthcare"
    assert ecartes["doublon_cotation"] == 2


def test_scan_couverture_historique_manquant_et_seuils_candidats(monkeypatch: pytest.MonkeyPatch) -> None:
    today_str = date.today().isoformat()
    df_bon = _faire_df(40, debut="2025-01-01", prix_base=20.0, pas=0.05, volume=50_000.0)
    # Recale les dates pour qu'elles soient récentes (non périmées)
    df_bon.index = pd.date_range(end=today_str, periods=len(df_bon), freq="B")
    df_bon.iloc[-1, df_bon.columns.get_loc("Volume")] = 150_000.0  # ratio = 3.0 >= 1.5

    df_faible = df_bon.copy()
    df_faible.iloc[-1, df_faible.columns.get_loc("Volume")] = 55_000.0  # ratio = 1.1 < 1.5

    # Titre avec volume >= 1.5 mais hausse 1m > 25% et score <= 0
    df_negatif = df_bon.copy()
    df_negatif.iloc[-1, df_negatif.columns.get_loc("Volume")] = 78_000.0  # ratio = 1.56 (+14 pts)
    df_negatif.iloc[-1, df_negatif.columns.get_loc("Close")] = float(df_negatif["Close"].iloc[-22]) * 1.40  # +40% (-30 pts)

    quotes_fake = [
        {"symbol": "BON", "longName": "Bon Tech Inc", "currency": "EUR", "marketCap": 500_000_000, "regularMarketPrice": 22.0, "regularMarketVolume": 150_000, "averageDailyVolume3Month": 50_000, "marketState": "CLOSED"},
        {"symbol": "FAIBLE", "longName": "Faible Tech Inc", "currency": "EUR", "marketCap": 500_000_000, "regularMarketPrice": 22.0, "regularMarketVolume": 55_000, "averageDailyVolume3Month": 50_000, "marketState": "CLOSED"},
        {"symbol": "NEG", "longName": "Negatif Tech Inc", "currency": "EUR", "marketCap": 5_000_000_000, "regularMarketPrice": 30.0, "regularMarketVolume": 78_000, "averageDailyVolume3Month": 50_000, "marketState": "CLOSED"},
        {"symbol": "MANQ", "longName": "Manquant Tech Inc", "currency": "EUR", "marketCap": 500_000_000, "regularMarketPrice": 22.0, "regularMarketVolume": 200_000, "averageDailyVolume3Month": 50_000, "marketState": "CLOSED"},
    ]

    monkeypatch.setattr(marche, "_requetes_scan", lambda: [("eq_test", object(), "Technology")])
    monkeypatch.setattr(marche.yf, "screen", lambda req, **kw: {"total": 4, "quotes": quotes_fake})
    monkeypatch.setattr(marche, "_taux_vers_eur", lambda devise, cache=None: 1.0)
    monkeypatch.setattr(
        marche.yf,
        "download",
        lambda lot, **kw: pd.concat({"BON": df_bon, "FAIBLE": df_faible, "NEG": df_negatif}, axis=1),
    )

    res = marche.scan(limite=5)
    assert res["ok"] is True
    assert [c["ticker"] for c in res["candidats"]] == ["BON"]
    assert res["candidats"][0]["volume_ratio"] >= 1.5
    assert res["candidats"][0]["score"] > 0

    cov = res["couverture"]
    assert cov["total_annonce"] == 4
    assert cov["recus"] == 4
    assert cov["apres_filtres"] == 4
    assert cov["historiques_demandes"] == 4
    assert cov["historiques_recus"] == 3
    assert cov["ecartes"]["historique_manquant"] == 1
    assert cov["ecartes"]["volume_ratio_insuffisant"] == 1
    assert cov["ecartes"]["score_non_positif"] == 1
    assert any("MANQ" in s for s in res["sources_en_erreur"])



def test_est_fonds() -> None:
    assert marche.est_fonds({"industry": "Asset Management", "fullTimeEmployees": None})
    assert not marche.est_fonds({"industry": "Asset Management", "fullTimeEmployees": 26000})
    assert not marche.est_fonds({"industry": "Biotechnology"})


def test_scan_retente_les_historiques_manquants(monkeypatch: pytest.MonkeyPatch) -> None:
    df = _faire_df(40, debut="2025-01-01", prix_base=20.0, pas=0.05, volume=50_000.0)
    df.index = pd.date_range(end=date.today().isoformat(), periods=len(df), freq="B")
    df.iloc[-1, df.columns.get_loc("Volume")] = 150_000.0
    quotes = [
        {"symbol": s, "longName": nom, "currency": "EUR", "marketCap": 500_000_000, "regularMarketPrice": 22.0,
         "regularMarketVolume": 150_000, "averageDailyVolume3Month": 50_000, "marketState": "CLOSED"}
        for s, nom in (("AAA", "Alpha Robotique"), ("BBB", "Beta Vaccins"))
    ]
    appels: list[list[str]] = []

    def download(lot, **kw):
        appels.append(list(lot))
        return pd.concat({lot[-1] if len(appels) > 1 else "AAA": df}, axis=1)

    monkeypatch.setattr(marche, "_requetes_scan", lambda: [("eq_test", object(), "Technology")])
    monkeypatch.setattr(marche.yf, "screen", lambda req, **kw: {"total": 2, "quotes": quotes})
    monkeypatch.setattr(marche, "_taux_vers_eur", lambda devise, cache=None: 1.0)
    monkeypatch.setattr(marche.yf, "download", download)
    res = marche.scan(limite=5)
    assert appels[1:] == [["BBB"]]
    assert {c["ticker"] for c in res["candidats"]} == {"AAA", "BBB"}
    assert res["sources_en_erreur"] == []


def test_cours_aberrants_signales() -> None:
    df = _faire_df(60, debut="2025-01-01", prix_base=80.0, pas=0.0, volume=50_000.0)
    df.iloc[::7, df.columns.get_loc("Close")] /= 100.0  # couronnes et centimes mélangés
    m = marche.calculer_metriques_historique(df, devise="EUR", taux_eur=1.0)
    assert m["volatilite_annuelle_pct"] > marche.VOLATILITE_ABERRANTE_PCT
    assert any("erronés" in a for a in m["alertes"])


def test_filtrer_quotes_convertit_sek_gbp_ila_zac_et_exclut_taux_absent() -> None:
    taux = {"SEK": 0.09, "GBP": 1.2, "ILS": 0.25, "ZAR": 0.05, "NOK": None}
    quotes = [
        # SEK : 500 M SEK = 45 M EUR (< 100 M EUR) -> hors_cap
        {"symbol": "PETIT.ST", "longName": "Petit AB", "currency": "SEK", "marketCap": 500_000_000, "regularMarketPrice": 20.0},
        # SEK : 5 Md SEK = 450 M EUR, mais 8 SEK = 0.72 EUR (< 1 EUR) -> prix_bas
        {"symbol": "BAS.ST", "longName": "Bas AB", "currency": "SEK", "marketCap": 5_000_000_000, "regularMarketPrice": 8.0},
        # SEK : 5 Md SEK = 450 M EUR, 15 SEK = 1.35 EUR -> retenu
        {"symbol": "EGTX.ST", "longName": "Egetis AB", "currency": "SEK", "marketCap": 5_000_000_000, "regularMarketPrice": 15.0},
        # GBp : prix en pence (100 GBp = 1 GBP = 1.20 EUR), marketCap déjà en livres (500 M GBP = 600 M EUR) -> retenu
        {"symbol": "UKOK.L", "longName": "UK Ok plc", "currency": "GBp", "marketCap": 500_000_000, "regularMarketPrice": 100.0},
        # GBX : 50 pence = 0.60 EUR (< 1 EUR) -> prix_bas
        {"symbol": "UKBAS.L", "longName": "UK Bas plc", "currency": "GBX", "marketCap": 500_000_000, "regularMarketPrice": 50.0},
        # ILA : 500 agorot = 5 ILS = 1.25 EUR, cap 1 Md ILS = 250 M EUR -> retenu
        {"symbol": "ILOK.TA", "longName": "Israel Ok", "currency": "ILA", "marketCap": 1_000_000_000, "regularMarketPrice": 500.0},
        # ZAc : 1000 cents = 10 ZAR = 0.50 EUR (< 1 EUR) -> prix_bas
        {"symbol": "ZABAS.JO", "longName": "ZA Bas", "currency": "ZAc", "marketCap": 5_000_000_000, "regularMarketPrice": 1000.0},
        # Taux indisponible / devise inconnue / devise absente -> jamais traité comme EUR
        {"symbol": "NONOK.OL", "longName": "No Rate AS", "currency": "NOK", "marketCap": 500_000_000, "regularMarketPrice": 50.0},
        {"symbol": "INCONNU", "longName": "Unknown Corp", "currency": "XYZ", "marketCap": 500_000_000, "regularMarketPrice": 50.0},
        {"symbol": "SANSDEV", "longName": "No Currency", "marketCap": 500_000_000, "regularMarketPrice": 50.0},
    ]
    uniques, ecartes = marche.filtrer_et_dedoublonner_quotes(quotes, taux)
    par_sym = {q["symbol"]: q for q in uniques}
    assert set(par_sym) == {"EGTX.ST", "UKOK.L", "ILOK.TA"}
    assert par_sym["EGTX.ST"]["capitalisation_eur"] == pytest.approx(450_000_000.0)
    assert par_sym["EGTX.ST"]["prix_eur"] == pytest.approx(1.35)
    assert par_sym["UKOK.L"]["capitalisation_eur"] == pytest.approx(600_000_000.0)
    assert par_sym["UKOK.L"]["prix_eur"] == pytest.approx(1.20)
    assert par_sym["ILOK.TA"]["capitalisation_eur"] == pytest.approx(250_000_000.0)
    assert par_sym["ILOK.TA"]["prix_eur"] == pytest.approx(1.25)
    assert ecartes["hors_cap"] == 1
    assert ecartes["prix_bas"] == 3
    assert ecartes["devise_indisponible"] == 3


def test_scan_score_en_eur_et_une_requete_par_devise(monkeypatch: pytest.MonkeyPatch) -> None:
    df_sek = _faire_df(40, debut="2025-01-01", prix_base=15.0, pas=0.01, volume=500_000.0)
    df_sek.index = pd.date_range(end=date.today().isoformat(), periods=len(df_sek), freq="B")
    df_sek.iloc[-1, df_sek.columns.get_loc("Volume")] = 1_500_000.0  # ratio 3.0

    df_gbp = _faire_df(40, debut="2025-01-01", prix_base=100.0, pas=0.05, volume=500_000.0)
    df_gbp.index = pd.date_range(end=date.today().isoformat(), periods=len(df_gbp), freq="B")
    df_gbp.iloc[-1, df_gbp.columns.get_loc("Volume")] = 1_500_000.0  # ratio 3.0

    quotes = [
        # 5 Md SEK = 450 M EUR -> petite cap <= 2 Md EUR (+10 pts, pas +5 pts)
        {"symbol": "EGTX.ST", "longName": "Egetis AB", "currency": "SEK", "marketCap": 5_000_000_000,
         "regularMarketPrice": 15.0, "regularMarketVolume": 1_500_000, "averageDailyVolume3Month": 500_000, "marketState": "CLOSED"},
        {"symbol": "AUTRE.ST", "longName": "Autre AB", "currency": "SEK", "marketCap": 500_000_000,
         "regularMarketPrice": 20.0, "regularMarketVolume": 1_000_000, "averageDailyVolume3Month": 500_000, "marketState": "CLOSED"},
        {"symbol": "UK1.L", "longName": "UK One plc", "currency": "GBp", "marketCap": 500_000_000,
         "regularMarketPrice": 100.0, "regularMarketVolume": 1_500_000, "averageDailyVolume3Month": 500_000, "marketState": "CLOSED"},
        {"symbol": "UK2.L", "longName": "UK Two plc", "currency": "GBX", "marketCap": 500_000_000,
         "regularMarketPrice": 50.0, "regularMarketVolume": 1_500_000, "averageDailyVolume3Month": 500_000, "marketState": "CLOSED"},
        {"symbol": "BAD.OL", "longName": "Bad Rate AS", "currency": "NOK", "marketCap": 1_000_000_000,
         "regularMarketPrice": 50.0, "regularMarketVolume": 1_500_000, "averageDailyVolume3Month": 500_000, "marketState": "CLOSED"},
    ]

    appels_taux: list[str] = []
    taux_map = {"SEK": 0.09, "GBp": 1.2, "GBX": 1.2, "GBP": 1.2, "NOK": None}

    def faux_taux(devise, cache=None):
        appels_taux.append(devise)
        return taux_map.get(devise)

    monkeypatch.setattr(marche, "_requetes_scan", lambda: [("eq_test", object(), "Healthcare")])
    monkeypatch.setattr(marche.yf, "screen", lambda req, **kw: {"total": len(quotes), "quotes": quotes})
    monkeypatch.setattr(marche, "_taux_vers_eur", faux_taux)
    monkeypatch.setattr(
        marche.yf,
        "download",
        lambda lot, **kw: pd.concat({"EGTX.ST": df_sek, "UK1.L": df_gbp}, axis=1),
    )

    res = marche.scan(limite=5)
    assert res["ok"] is True
    # Une seule requête par devise de base : SEK, GBP (partagée entre GBp et GBX), NOK
    assert len(appels_taux) == 3
    par_sym = {c["ticker"]: c for c in res["candidats"]}
    assert set(par_sym) == {"EGTX.ST", "UK1.L"}
    assert any("Petite capitalisation <= 2 Md (+10.0 pts)" in r for r in par_sym["EGTX.ST"]["raisons"])
    assert par_sym["EGTX.ST"]["capitalisation_eur"] == pytest.approx(450_000_000.0)
    assert par_sym["UK1.L"]["capitalisation_eur"] == pytest.approx(600_000_000.0)
    assert res["couverture"]["ecartes"]["devise_indisponible"] == 1
    assert res["couverture"]["ecartes"]["hors_cap"] == 1
    assert res["couverture"]["ecartes"]["prix_bas"] == 1


def test_objectif_deux_fois_la_perte_et_ce_que_le_titre_a_fait() -> None:
    def prix(closes, haut=1.0, bas=1.0):
        return pd.DataFrame({"Close": closes, "High": [c * haut for c in closes], "Low": [c * bas for c in closes]})

    # ATR de 4 % : stop à -10 %, objectif à +20 %.
    monte = marche.calculer_objectif(prix([100 * 1.01**i for i in range(200)]), 4.0, 63)
    assert monte["passe_2_ans"] == {"objectif_pct": 100, "stop_pct": 0, "aucun_pct": 0}
    assert monte["hausse_necessaire_pct"] == 20 and monte["objectif_prix"] == pytest.approx(100 * 1.01**199 * 1.2, abs=.01)
    assert marche.calculer_objectif(prix([100 * .99**i for i in range(200)]), 4.0, 63)["passe_2_ans"]["stop_pct"] == 100
    plat = [100.0] * 200
    assert marche.calculer_objectif(prix(plat), 4.0, 63)["passe_2_ans"]["aucun_pct"] == 100
    assert marche.calculer_objectif(prix(plat, 1.3, .8), 4.0, 63)["passe_2_ans"]["stop_pct"] == 100  # les deux le même jour
    assert marche.calculer_objectif(prix(plat[:182]), 4.0, 63)["passe_2_ans"] is None  # 119 départs
    assert marche.calculer_objectif(prix(plat), None, 63) is None


def test_objectif_net_de_frais():
    df = pd.DataFrame({"Close": [100.0] * 200, "High": [100.5] * 200, "Low": [99.5] * 200})
    brut, net = marche.calculer_objectif(df, 3.0, 63), marche.calculer_objectif(df, 3.0, 63, 1.33)
    assert (brut["frais_compris"], net["frais_compris"]) == (False, True)
    assert net["hausse_necessaire_pct"] - 1.33 == pytest.approx(2 * (7.5 + 1.33), abs=.06)  # gain net = 2 fois la perte nette
    assert net["objectif_prix"] > brut["objectif_prix"]
    assert (brut["resultat_moyen_passe_pct"], net["resultat_moyen_passe_pct"]) == (0, -1.3)  # rien ne bouge : on perd les frais
    assert max(len(brut["note"]), len(net["note"])) <= 300
