# /// script
# requires-python = ">=3.13,<3.14"
# dependencies = ["pandas[pyarrow]", "yfinance", "numpy", "torch==2.14.1", "chronos-forecasting==3.0.0", "einops", "huggingface_hub", "safetensors", "tqdm"]
#
# [tool.uv.sources]
# torch = { index = "pytorch" }
#
# [[tool.uv.index]]
# name = "pytorch"
# url = "https://download.pytorch.org/whl/cu126"
# explicit = true
# ///
"""Prévision de hausse à 5 et 21 séances avec Kronos-base et Chronos-3-large évalués contre deux repères simples.

Lancé de façon autonome via `uv run --script backend/outils/prevision.py` par backend.processus ou en CLI.
N'importe rien de backend et ne vote en réunion que si son évaluation hors échantillon l'y autorise."""

from __future__ import annotations

import argparse
import contextlib
from datetime import date, datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import numpy as np
import pandas as pd
import yfinance as yf

# Réglages fixés avant le premier calcul. Ne pas les changer après avoir vu un résultat.
TITRES = [
    "NVDA", "AMD", "MSFT", "AAPL", "GOOGL", "AMZN", "META", "TSLA", "INTC", "PYPL",
    "LLY", "PFE", "MRNA", "REGN", "CRWD", "DDOG", "ENPH", "BA", "JPM", "XOM",
    "MC.PA", "OR.PA", "SAN.PA", "AI.PA", "CAP.PA", "TTE.PA", "AIR.PA", "ASML.AS", "SAP.DE", "SIE.DE",
    "BAYN.DE", "ALV.DE", "NOVO-B.CO", "NOKIA.HE", "NESN.SW", "ROG.SW", "AZN.L", "SHEL.L", "ENI.MI", "STMPA.PA",
    "BTC-EUR",
]
HORIZONS = (5, 21)
DEBUT_ORIGINES = "2025-09-01"  # les poids de Kronos datent du 2025-06-30
DEBUT_HISTORIQUE = "2022-01-01"
CONTEXTE = 400  # 400 + 21 <= 512 : la fenêtre de Kronos ne glisse jamais
TRAJECTOIRES = 101  # impair : jamais de probabilité à exactement 50 %
GRAINE = 42
TEMPERATURE, TOP_P = 1.0, 0.9  # valeurs du README de Kronos
TIRAGES_BOOTSTRAP = 10_000
MOIS_SEANCES, MOIS_JOURS_CRYPTO = 21, 30

KRONOS_COMMIT = "67b630e67f6a18c9e9be918d9b4337c960db1e9a"
POIDS = {
    "kronos": ("NeoQuasar/Kronos-base", "2b554741eca47781b64468546e77fef3e85130e6"),
    "tokenizer": ("NeoQuasar/Kronos-Tokenizer-base", "0e0117387f39004a9016484a186a908917e22426"),
    "chronos": ("amazon/chronos-3-large", "712f5c0eb6bb6a182ae2a6e2c74a13f5e9698b66"),
}
MODELES = ("chronos-3-large", "kronos-base")  # le plus rapide d'abord
LOT_KRONOS = 101  # séries par passe GPU (1 titre x 101 trajectoires) : tient dans 12 Go de VRAM

RACINE = Path(__file__).resolve().parents[2]
CACHE = RACINE / "data" / "cache"
KRONOS_DIR = RACINE / "data" / "kronos"
EVALUATION = RACINE / "data" / "evaluation_modeles.json"


# --- Calculs purs ---------------------------------------------------------------------------

def est_crypto(ticker: str) -> bool:
    return ticker.upper().endswith(("-EUR", "-USD"))


def dates_futures(derniere: pd.Timestamp, horizon: int, crypto: bool) -> pd.Series:
    """Calendrier supposé (jours ouvrés, ou tous les jours en crypto), sans regarder les vraies dates."""
    frequence = "D" if crypto else "B"
    return pd.Series(pd.date_range(derniere + pd.Timedelta(days=1), periods=horizon, freq=frequence))


def unite(df: pd.DataFrame, origine: pd.Timestamp, horizon: int, crypto: bool) -> dict | None:
    """Tout ce qu'un modèle ou un repère a le droit de voir : les barres strictement avant l'origine."""
    avant = df[df.index < origine]
    if len(avant) < CONTEXTE:
        return None
    x = avant.iloc[-CONTEXTE:]
    mois = MOIS_JOURS_CRYPTO if crypto else MOIS_SEANCES
    close = x["close"]
    return {
        "x": x.reset_index(drop=True),
        "x_dates": pd.Series(x.index),
        "y_dates": dates_futures(x.index[-1], horizon, crypto),
        "base": float(close.iloc[-1]),
        "momentum": bool(close.iloc[-1] > close.iloc[-1 - mois]),
    }


def issue(df: pd.DataFrame, origine: pd.Timestamp, horizon: int, base: float) -> bool | None:
    """Hausse réalisée à la h-ième barre à partir de l'origine ; None si elle n'existe pas encore."""
    apres = df["close"][df.index >= origine]
    return None if len(apres) < horizon else bool(apres.iloc[horizon - 1] > base)


def origines(historiques: dict[str, pd.DataFrame], horizon: int) -> list[pd.Timestamp]:
    """Une date commune à toutes les actions toutes les `horizon` dates : fenêtres sans chevauchement."""
    commun = None
    for ticker, df in historiques.items():
        if not est_crypto(ticker):
            commun = df.index if commun is None else commun.intersection(df.index)
    if commun is None:
        return []
    return list(commun[commun >= pd.Timestamp(DEBUT_ORIGINES)].sort_values()[::horizon])


def taux_hausse_connu(historiques: dict[str, pd.DataFrame], origine: pd.Timestamp, horizon: int) -> float:
    """Part des fenêtres de `horizon` barres, terminées avant l'origine, qui ont monté (tous titres)."""
    hausses = total = 0
    for df in historiques.values():
        close = df["close"][df.index < origine].to_numpy()
        if len(close) > horizon:
            hausses += int((close[horizon:] > close[:-horizon]).sum())
            total += len(close) - horizon
    return hausses / total


def probabilite_trajectoires(finaux, base: float) -> float:
    return float(np.mean(np.asarray(finaux) > base))


def probabilite_quantiles(niveaux, valeurs, base: float) -> float:
    """1 - F(base), F interpolée entre les quantiles (bornée aux niveaux extrêmes)."""
    return float(1.0 - np.interp(base, np.maximum.accumulate(valeurs), niveaux))


def brier(p, y) -> float:
    return float(np.mean((np.asarray(p, float) - np.asarray(y, float)) ** 2))


def ic_bootstrap_dates(dates, ok_modele, ok_monter, ok_momentum, tirages=TIRAGES_BOOTSTRAP, graine=GRAINE):
    """IC 95 % (points) de précision(modèle) - meilleur repère, en rééchantillonnant les dates entières."""
    somme = pd.DataFrame({"d": dates, "m": ok_modele, "u": ok_monter, "v": ok_momentum, "n": 1}).groupby("d").sum()
    valeurs = somme[["m", "u", "v", "n"]].to_numpy(float)
    choix = np.random.default_rng(graine).integers(0, len(valeurs), (tirages, len(valeurs)))
    m, u, v, n = valeurs[choix].sum(axis=1).T
    bas, haut = np.percentile((m - np.maximum(u, v)) / n * 100, [2.5, 97.5])
    return float(bas), float(haut)


def metriques(lignes: list[dict]) -> dict:
    """lignes : date, hausse, p, momentum, ref."""
    y = np.array([ligne["hausse"] for ligne in lignes], bool)
    p = np.array([ligne["p"] for ligne in lignes], float)
    ok_modele = (p > 0.5) == y
    ok_momentum = np.array([ligne["momentum"] for ligne in lignes], bool) == y
    bas, haut = ic_bootstrap_dates([ligne["date"] for ligne in lignes], ok_modele, y, ok_momentum)
    score = brier(p, y)
    reference = brier([ligne["ref"] for ligne in lignes], y)
    meilleur = max(y.mean(), ok_momentum.mean())
    return {
        "nb_previsions": len(lignes),
        "nb_dates": len({ligne["date"] for ligne in lignes}),
        "precision_sens_pct": round(float(ok_modele.mean()) * 100, 2),
        "precision_toujours_monter_pct": round(float(y.mean()) * 100, 2),
        "precision_momentum_pct": round(float(ok_momentum.mean()) * 100, 2),
        "ecart_meilleur_repere_pts": round(float(ok_modele.mean() - meilleur) * 100, 2),
        "ic95_ecart_pts": [round(bas, 2), round(haut, 2)],
        "brier": round(score, 4),
        "brier_reference": round(reference, 4),
        "predit_hausse_pct": round(float((p > 0.5).mean()) * 100, 2),
        "peut_voter": bool(bas > 0 and score < reference),
    }


# --- Données --------------------------------------------------------------------------------

def historique(ticker: str, rafraichir: bool = False) -> pd.DataFrame:
    """OHLCV ajusté, barres terminées seulement, gardé dans data/cache pour la journée."""
    fichier = CACHE / f"prevision_{ticker}.csv"
    aujourd_hui = datetime.now(timezone.utc).date()
    frais = fichier.exists() and datetime.fromtimestamp(fichier.stat().st_mtime, timezone.utc).date() == aujourd_hui
    if rafraichir or not frais:
        brut = yf.Ticker(ticker).history(start=DEBUT_HISTORIQUE, auto_adjust=True, timeout=20)
        if brut.empty:
            raise ValueError(f"aucune donnée Yahoo pour {ticker}")
        brut.index = pd.to_datetime(brut.index.date)
        brut = brut[brut.index < pd.Timestamp(aujourd_hui)]  # la barre du jour peut être incomplète
        df = brut.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]]
        df = df.dropna(subset=["open", "high", "low", "close"]).fillna({"volume": 0})
        CACHE.mkdir(parents=True, exist_ok=True)
        df.to_csv(fichier, index_label="date")
    df = pd.read_csv(fichier, index_col="date", parse_dates=True)
    if df.empty or (df[["open", "high", "low", "close"]] <= 0).any().any():
        raise ValueError(f"historique vide ou prix non positif pour {ticker}")
    return df


# --- Modèles (imports tardifs) --------------------------------------------------------------

def _appareil() -> str:
    import torch

    return "cuda" if torch.cuda.is_available() else "cpu"


def _telecharger(cle: str) -> str:
    os.environ.setdefault("HF_HOME", str(RACINE / "data" / "hf"))
    from huggingface_hub import snapshot_download

    depot, revision = POIDS[cle]
    return snapshot_download(depot, revision=revision, allow_patterns=["*.json", "*.safetensors"])


def _code_kronos() -> None:
    if not KRONOS_DIR.exists():
        subprocess.run(["git", "clone", "-q", "https://github.com/shiyu-coder/Kronos", str(KRONOS_DIR)], check=True)
        subprocess.run(["git", "-C", str(KRONOS_DIR), "checkout", "-q", KRONOS_COMMIT], check=True)
    tete = (KRONOS_DIR / ".git" / "HEAD").read_text(encoding="utf-8").strip()
    if tete != KRONOS_COMMIT:
        raise RuntimeError(f"data/kronos n'est pas au commit relu {KRONOS_COMMIT}")
    sys.path.insert(0, str(KRONOS_DIR))


def charger(nom: str):
    """Renvoie predire(unites, horizon) -> [{p, q10, q50, q90}] pour le modèle demandé."""
    import torch

    appareil = _appareil()
    if nom == "kronos-base":
        chemin_tok, chemin_modele = _telecharger("tokenizer"), _telecharger("kronos")
        _code_kronos()
        from model import Kronos, KronosPredictor, KronosTokenizer

        predicteur = KronosPredictor(
            Kronos.from_pretrained(chemin_modele).eval(),
            KronosTokenizer.from_pretrained(chemin_tok).eval(),
            device=appareil,
            max_context=512,
        )

        def predire(unites, horizon):
            torch.manual_seed(GRAINE)
            sorties = []
            par_lot = max(1, LOT_KRONOS // TRAJECTOIRES)
            for debut in range(0, len(unites), par_lot):
                lot = unites[debut : debut + par_lot]
                # predict_batch moyenne sample_count : on répète la série pour garder chaque trajectoire
                repete = [u for u in lot for _ in range(TRAJECTOIRES)]
                # float16 sur GPU : environ deux fois plus rapide
                with torch.autocast("cuda", dtype=torch.float16, enabled=appareil == "cuda"):
                    preds = predicteur.predict_batch(
                        [u["x"] for u in repete],
                        [u["x_dates"] for u in repete],
                        [u["y_dates"] for u in repete],
                        pred_len=horizon, T=TEMPERATURE, top_p=TOP_P, sample_count=1, verbose=False,
                    )
                finaux = np.array([p["close"].iloc[-1] for p in preds]).reshape(len(lot), TRAJECTOIRES)
                for u, f in zip(lot, finaux):
                    q10, q50, q90 = np.quantile(f, [0.1, 0.5, 0.9])
                    sorties.append({"p": probabilite_trajectoires(f, u["base"]), "q10": q10, "q50": q50, "q90": q90})
                if len(sorties) % 100 < par_lot or len(sorties) == len(unites):
                    print(f"  kronos h={horizon} : {len(sorties)}/{len(unites)}", file=sys.stderr, flush=True)
            return sorties

        return predire

    chemin = _telecharger("chronos")
    from chronos import Chronos3Pipeline

    pipeline = Chronos3Pipeline.from_pretrained(chemin, device_map=appareil)

    def predire(unites, horizon):
        torch.manual_seed(GRAINE)
        niveaux = list(pipeline.quantiles)
        # cross_learning=False : sinon une série lirait les autres du lot, donc des origines plus tardives.
        # trend_differencing=True : le réglage de predict_df pour des données journalières.
        quantiles, _ = pipeline.predict_quantiles(
            [torch.tensor(u["x"]["close"].to_numpy(), dtype=torch.float32) for u in unites],
            prediction_length=horizon,
            quantile_levels=niveaux,
            cross_learning=False,
            trend_differencing=True,
            batch_size=32,  # réduit de 64 à 32 pour chronos-3-large sur 12 Go de VRAM
        )
        sorties = []
        for u, q in zip(unites, quantiles):
            valeurs = q[0, horizon - 1].float().cpu().numpy()
            q10, q50, q90 = np.interp([0.1, 0.5, 0.9], niveaux, valeurs)
            sorties.append({"p": probabilite_quantiles(niveaux, valeurs, u["base"]), "q10": q10, "q50": q50, "q90": q90})
        return sorties

    return predire


# --- Commandes ------------------------------------------------------------------------------

def reglages() -> dict:
    return {
        "titres": TITRES, "horizons": list(HORIZONS), "debut_origines": DEBUT_ORIGINES,
        "debut_historique": DEBUT_HISTORIQUE, "contexte_barres": CONTEXTE, "trajectoires_kronos": TRAJECTOIRES,
        "graine": GRAINE, "precision_kronos": "float16 (GPU)", "temperature": TEMPERATURE, "top_p": TOP_P, "tirages_bootstrap": TIRAGES_BOOTSTRAP,
        "kronos_commit": KRONOS_COMMIT, "poids": {k: "@".join(v) for k, v in POIDS.items()},
    }


def evaluer() -> dict:
    debut = time.time()
    historiques, erreurs = {}, []
    for ticker in TITRES:
        try:
            df = historique(ticker)
            if (df.index < pd.Timestamp(DEBUT_ORIGINES)).sum() < CONTEXTE:
                raise ValueError(f"moins de {CONTEXTE} barres avant {DEBUT_ORIGINES}")
            historiques[ticker] = df
        except Exception as e:
            erreurs.append(f"{ticker} : {e}")

    plan = {h: origines(historiques, h) for h in HORIZONS}
    taches = {}
    for h in HORIZONS:
        taches[h] = []
        for d in plan[h]:
            reference = taux_hausse_connu(historiques, d, h)
            for ticker, df in historiques.items():
                u = unite(df, d, h, est_crypto(ticker))
                hausse = None if u is None else issue(df, d, h, u["base"])
                if hausse is not None:
                    taches[h].append((u, {
                        "ticker": ticker, "date": d.date().isoformat(), "hausse": hausse,
                        "momentum": u["momentum"], "ref": reference,
                    }))

    sortie = {
        "ok": True,
        "date": date.today().isoformat(),
        "reglages": reglages(),
        "origines": {str(h): [d.date().isoformat() for d in plan[h]] for h in HORIZONS},
        "derniere_barre": max(df.index[-1] for df in historiques.values()).date().isoformat(),
        "sources_en_erreur": erreurs,
    }
    # Écrit avant le premier calcul : la preuve des réglages.
    CACHE.mkdir(parents=True, exist_ok=True)
    (CACHE / "prevision_reglages.json").write_text(
        json.dumps(sortie, ensure_ascii=False, indent=1), encoding="utf-8")

    resultats = {}
    for nom in MODELES:
        predire = charger(nom)
        resultats[nom] = {}
        for h in HORIZONS:
            t0 = time.time()
            previsions = predire([u for u, _ in taches[h]], h)
            lignes = [{**ligne, "p": prev["p"]} for (_, ligne), prev in zip(taches[h], previsions)]
            (CACHE / f"prevision_lignes_{nom}_{h}.json").write_text(json.dumps(lignes), encoding="utf-8")
            resultats[nom][str(h)] = metriques(lignes)
            print(f"{nom} h={h} : {time.time() - t0:.0f} s", file=sys.stderr, flush=True)
        del predire

    sortie.update(
        appareil=_appareil(),
        duree_s=round(time.time() - debut),
        resultats=resultats,
        limites=[
            "Titres choisis aujourd'hui : biais du survivant.",
            f"Peu de dates à 21 séances ({len(plan[21])}) : intervalle large et fragile.",
            "Quatre tests (2 modèles x 2 horizons) sans correction de comparaisons multiples.",
            "Deuxième série de modèles essayée sur les mêmes dates : risque accru de réussite par chance.",
            "Chronos-3 : sa fiche déclare une coupure au 2025-01-15, non vérifiable ; indépendance des données d'entraînement non garantie.",
            "Une seule période (depuis septembre 2025) : un seul régime de marché.",
        ],
    )
    EVALUATION.write_text(json.dumps(sortie, ensure_ascii=False, indent=1, allow_nan=False), encoding="utf-8")
    return sortie


def prevoir(ticker: str, horizon: int) -> dict:
    ticker = ticker.upper()
    df = historique(ticker, rafraichir=True)
    age = (date.today() - df.index[-1].date()).days
    if age > 4:
        raise ValueError(f"dernier prix vieux de {age} jours : périmé")
    u = unite(df, df.index[-1] + pd.Timedelta(days=1), horizon, est_crypto(ticker))
    if u is None:
        raise ValueError(f"moins de {CONTEXTE} barres d'historique pour {ticker}")
    evaluation = json.loads(EVALUATION.read_text(encoding="utf-8")) if EVALUATION.exists() else None
    if evaluation:
        resultats = evaluation.get("resultats")
        manquants = [nom for nom in MODELES if not isinstance(resultats, dict) or str(horizon) not in resultats.get(nom, {})]
        if manquants:
            raise ValueError(
                f"l'évaluation ({EVALUATION.name}) ne contient pas {', '.join(manquants)} "
                f"pour l'horizon {horizon} : lance d'abord « evaluer »"
            )

    modeles = {}
    for nom in MODELES:
        r = charger(nom)([u], horizon)[0]
        fiabilite = evaluation["resultats"][nom][str(horizon)] if evaluation else "non évalué"
        rendement = lambda prix: round((float(prix) / u["base"] - 1) * 100, 2)
        modeles[nom] = {
            "probabilite_hausse_pct": round(r["p"] * 100, 1),
            "rendement_median_pct": rendement(r["q50"]),
            "intervalle_10_90_pct": [rendement(r["q10"]), rendement(r["q90"])],
            "fiabilite": fiabilite,
            "peut_voter": bool(evaluation and fiabilite["peut_voter"]),
        }
    return {
        "ok": True, "ticker": ticker, "horizon": horizon, "prix_base": round(u["base"], 4),
        "date_prix": df.index[-1].date().isoformat(),
        "date_evaluation": evaluation["date"] if evaluation else None, "modeles": modeles,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="commande", required=True)
    sub.add_parser("evaluer")
    p = sub.add_parser("prevoir")
    p.add_argument("ticker")
    p.add_argument("--horizon", type=int, choices=HORIZONS, default=5)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        with contextlib.redirect_stdout(sys.stderr):  # stdout réservé au JSON
            sortie = evaluer() if args.commande == "evaluer" else prevoir(args.ticker, args.horizon)
        print(json.dumps(sortie, ensure_ascii=False, allow_nan=False))
        return 0
    except Exception as e:
        print(json.dumps({"ok": False, "erreur": str(e)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main())
