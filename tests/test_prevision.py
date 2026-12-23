"""Tests hors ligne des calculs purs de backend.outils.prevision, sans charger torch.

Exécutés par pytest dans l'environnement principal du projet.
Ne télécharge aucun modèle et n'appelle pas Yahoo Finance."""

import json
import sys

import numpy as np
import pandas as pd
import pytest

from backend import reunion
from backend.outils import prevision as p


def _histo(n=700, debut="2023-06-01", graine=0, freq="B"):
    dates = pd.date_range(debut, periods=n, freq=freq)
    close = 100 * np.exp(np.random.default_rng(graine).normal(0, 0.01, n).cumsum())
    return pd.DataFrame(
        {"open": close, "high": close, "low": close, "close": close, "volume": 1000.0}, index=dates)


def test_sans_torch():
    assert "torch" not in sys.modules


def test_probabilites():
    assert p.probabilite_trajectoires([9, 10, 11, 12], 10) == 0.5  # égalité = pas une hausse
    niveaux, valeurs = [0.1, 0.5, 0.9], [90, 100, 110]
    assert p.probabilite_quantiles(niveaux, valeurs, 100) == 0.5
    assert np.isclose(p.probabilite_quantiles(niveaux, valeurs, 95), 0.7)
    assert np.isclose(p.probabilite_quantiles(niveaux, valeurs, 50), 0.9)  # borné aux niveaux extrêmes


def test_brier():
    assert p.brier([1, 0], [1, 0]) == 0
    assert p.brier([0.5, 0.5], [1, 0]) == 0.25


def test_aucune_fuite():
    histos = {"A": _histo(), "B": _histo(graine=1)}
    origine = histos["A"].index[600]
    truques = {}
    for nom, df in histos.items():
        truque = df.copy()
        truque.loc[truque.index >= origine] *= 37.0
        truques[nom] = truque
    avant = p.unite(histos["A"], origine, 21, False)
    apres = p.unite(truques["A"], origine, 21, False)
    pd.testing.assert_frame_equal(avant["x"], apres["x"])  # la normalisation de Kronos ne lit que x
    pd.testing.assert_series_equal(avant["x_dates"], apres["x_dates"])
    pd.testing.assert_series_equal(avant["y_dates"], apres["y_dates"])
    assert (avant["base"], avant["momentum"]) == (apres["base"], apres["momentum"])
    assert p.taux_hausse_connu(histos, origine, 21) == p.taux_hausse_connu(truques, origine, 21)
    assert avant["x_dates"].iloc[-1] < origine and len(avant["x"]) == p.CONTEXTE


def test_issue_et_calendrier():
    df = _histo(10)
    assert p.issue(df, df.index[5], 5, 0.0) is True
    assert p.issue(df, df.index[6], 5, 0.0) is None  # pas encore échu
    vendredi = pd.Timestamp("2026-01-02")
    assert p.dates_futures(vendredi, 2, False).dt.day.tolist() == [5, 6]
    assert p.dates_futures(vendredi, 2, True).dt.day.tolist() == [3, 4]


def test_origines_sans_chevauchement():
    histos = {"A": _histo(), "B": _histo().drop(_histo().index[620]), "BTC-EUR": _histo(900, freq="D")}
    dates = p.origines(histos, 21)
    assert dates[0] >= pd.Timestamp(p.DEBUT_ORIGINES)
    for ticker in ("A", "B"):
        rangs = histos[ticker].index.get_indexer(dates)
        assert (rangs >= 0).all() and (np.diff(rangs) >= 21).all()


def test_bootstrap_par_date():
    # 2 dates seulement : le modèle a tout juste à l'une, tout faux à l'autre. L'IC doit couvrir les deux,
    # quel que soit le nombre de titres par date.
    n = 500
    dates = ["d1"] * n + ["d2"] * n
    modele = [True] * n + [False] * n
    moitie = [True, False] * n
    assert p.ic_bootstrap_dates(dates, modele, moitie, moitie) == (-50.0, 50.0)


def test_metriques_et_vote():
    base = [
        {"date": f"d{d}", "hausse": i % 2 == 0, "momentum": True, "ref": 0.5}
        for d in range(10) for i in range(4)
    ]
    parfait = p.metriques([{**ligne, "p": float(ligne["hausse"])} for ligne in base])
    assert parfait["precision_sens_pct"] == 100 and parfait["precision_toujours_monter_pct"] == 50
    assert parfait["brier_reference"] == 0.25 and parfait["peut_voter"]
    assert not p.metriques([{**ligne, "p": 0.9} for ligne in base])["peut_voter"]


def test_la_reunion_connait_les_modeles_actuels():
    assert reunion.MODELES_ORACLE == p.MODELES


def test_prevoir_erreur_claire_si_evaluation_obsolete(tmp_path, monkeypatch):
    eval_f = tmp_path / "evaluation_modeles.json"
    eval_f.write_text(json.dumps({"date": "2026-12-23", "resultats": {"chronos-3-base": {"21": {"peut_voter": False}}}}), encoding="utf-8")
    df = _histo(500)
    df.index = pd.date_range(end=pd.Timestamp.today().normalize() - pd.Timedelta(days=1), periods=len(df), freq="B")
    monkeypatch.setattr(p, "EVALUATION", eval_f)
    monkeypatch.setattr(p, "historique", lambda ticker, rafraichir=False: df)
    monkeypatch.setattr(p, "charger", lambda nom: pytest.fail("ne doit pas charger les modèles"))
    with pytest.raises(ValueError, match="chronos-3-large, kronos-base"):
        p.prevoir("NVDA", 21)
