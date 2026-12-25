"""Données de marché Yahoo Finance : indicateurs d'un titre, scan de volumes anormaux, calcul de mise et backtest.

Appelé en sous-processus par backend.reunion (`python -m backend.outils.marche`), par carnet et moniteur, ou en CLI.
Ne prend aucune décision d'investissement et n'écrit aucun fichier sur le disque."""

from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import json
import math
import re
import statistics
import sys
from typing import Any

import pandas as pd
import yfinance as yf

TIMEOUT_RESEAU = 20
TAILLE_PAGE_SCAN = 250
MAX_HISTORIQUES_SCAN = 400  # large : pendant la séance, le volume du jour est partiel et classe mal
LOT_TELECHARGEMENT_SCAN = 50
FRAIS_BACKTEST_AR_PCT = (2.0 / 150.0) * 100.0  # 2 € aller-retour sur 150 €
BENCHMARK_MONDE = "IWDA.AS"
STOP_ATR = 2.5  # distance au stop, en ATR 14
DEPARTS_MIN = 120  # achats passés simulés ; en dessous, un pourcentage ne veut rien dire
VOLATILITE_ABERRANTE_PCT = 500.0  # au-delà : erreur d'unité ou de cotation, pas un vrai marché

REGIONS_EUROPE = ["fr", "de", "nl", "gb", "ch", "se", "dk", "it", "es", "be", "fi", "ie"]
SOUS_UNITES_DEVISE = {"GBp": "GBP", "GBX": "GBP", "ILA": "ILS", "ZAc": "ZAR"}

SUFFIXES_SOCIETE = {
    "inc", "incorporated", "corp", "corporation", "ltd", "limited", "plc",
    "sa", "se", "ag", "nv", "bv", "ab", "asa", "as", "oyj", "spa", "gmbh",
    "co", "company", "holdings", "holding", "group", "grp", "adr", "ads",
    "ord", "reg", "registered", "shs", "shares", "srl", "kgaa",
}

SCREENERS_PREDEFINIS = [
    "aggressive_small_caps",
    "small_cap_gainers",
    "growth_technology_stocks",
    "most_actives",
]

# ~30 actions US et Europe sur 10 ans, incluant des perdantes notables
UNIVERS_BACKTEST = [
    # US (gagnantes + perdantes : INTC, PYPL, ZM, PFE, BIIB, WBA, BA, SNAP, TDOC, ENPH, MRNA)
    "NVDA", "AMD", "MSFT", "AAPL", "LLY", "ISRG", "REGN", "CRWD", "DDOG", "ENPH",
    "MRNA", "INTC", "PYPL", "ZM", "PFE", "BIIB", "WBA", "BA", "SNAP", "TDOC",
    # Europe (gagnantes + perdantes : WLN.PA, ATO.PA, BAYN.DE, NOKIA.HE)
    "SAN.PA", "MC.PA", "AI.PA", "CAP.PA", "WLN.PA", "ATO.PA", "OR.PA", "ASML.AS",
    "SAP.DE", "BAYN.DE", "NOVO-B.CO", "NOKIA.HE",
]


def _est_fini(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val)


def _arrondir(val: Any, decimales: int = 2) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return round(f, decimales) if math.isfinite(f) else None


def _nettoyer_json(obj: Any) -> Any:
    if obj is None or isinstance(obj, (bool, str)):
        return obj
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, pd.Timestamp):
        return None if pd.isna(obj) else obj.date().isoformat()
    if isinstance(obj, int):
        return int(obj)
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if hasattr(obj, "item"):
        return _nettoyer_json(obj.item())
    if isinstance(obj, dict):
        return {str(k): _nettoyer_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_nettoyer_json(v) for v in obj]
    return str(obj)


def _ecrire_json(data: dict[str, Any]) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(_nettoyer_json(data), ensure_ascii=False, allow_nan=False))


def extraire_serie_ticker(df: pd.DataFrame | None, ticker: str | None = None) -> pd.DataFrame:
    """Extrait un DataFrame OHLCV simple depuis un retour yf.download/history (MultiIndex ou non)."""
    if df is None or df.empty:
        return pd.DataFrame()

    out = df
    if isinstance(out.columns, pd.MultiIndex):
        lvl0 = out.columns.get_level_values(0)
        lvl1 = out.columns.get_level_values(1)
        if ticker is not None and ticker in lvl0:
            out = out[ticker]
        elif ticker is not None and ticker in lvl1:
            out = out.xs(ticker, axis=1, level=1)
        elif ticker is not None:  # absent de la réponse : ne jamais prendre les cours d'un autre titre
            return pd.DataFrame()
        elif "Close" in lvl0 and len(lvl1.unique()) == 1:
            out = out.droplevel(1, axis=1)
        elif "Close" in lvl1 and len(lvl0.unique()) == 1:
            out = out.droplevel(0, axis=1)
        else:
            return pd.DataFrame()

    if isinstance(out.columns, pd.MultiIndex):
        out = out.copy()
        out.columns = out.columns.get_level_values(0)
    else:
        out = out.copy()

    if "Close" not in out.columns:
        return pd.DataFrame()

    out = out.dropna(subset=["Close"])
    if out.empty:
        return pd.DataFrame()

    idx = pd.to_datetime(out.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    out.index = idx
    out = out.sort_index()
    out = out[~out.index.duplicated(keep="last")]

    if "Volume" not in out.columns:
        out["Volume"] = float("nan")
    return out


def _rendement_fenetre(close: pd.Series, nb_seances: int) -> float | None:
    if len(close) <= nb_seances:
        return None
    debut = float(close.iloc[-(nb_seances + 1)])
    fin = float(close.iloc[-1])
    if not (_est_fini(debut) and _est_fini(fin)) or debut <= 0:
        return None
    return (fin / debut - 1.0) * 100.0


def calculer_metriques_historique(
    df: pd.DataFrame,
    est_crypto: bool = False,
    today: date | None = None,
    seance_en_cours: bool = False,
    taux_eur: float | None = None,
    devise: str | None = None,
) -> dict[str, Any]:
    """Calcule les indicateurs de snapshot à partir d'un historique OHLCV (fonction pure)."""
    if df.empty or "Close" not in df.columns:
        return {"ok": False, "erreur": "Historique vide ou sans colonne Close."}

    today = today or date.today()
    close = df["Close"].astype(float)
    prix = float(close.iloc[-1])
    if not _est_fini(prix) or prix <= 0:
        return {"ok": False, "erreur": "Dernier prix invalide."}

    date_prix = df.index[-1].date()
    age_jours = (today - date_prix).days
    perime = age_jours > 4
    jours_an = 365 if est_crypto else 252
    alertes: list[str] = []

    if perime:
        alertes.append(f"Prix périmé ({age_jours} jours calendaires depuis le {date_prix.isoformat()}).")

    facteur_devise = 0.01 if devise in SOUS_UNITES_DEVISE else 1.0
    prix_eur = prix * facteur_devise * taux_eur if _est_fini(taux_eur) else None
    if devise and devise != "EUR" and prix_eur is None:
        alertes.append(f"Taux de change {devise}/EUR indisponible.")

    # Rendements
    nb_1m, nb_3m, nb_12m = (30, 90, 365) if est_crypto else (21, 63, 252)
    r1m = _rendement_fenetre(close, nb_1m)
    r3m = _rendement_fenetre(close, nb_3m)
    r12m = _rendement_fenetre(close, nb_12m)

    # Volatilité annualisée et drawdown max sur 1 an
    close_1a = close.iloc[-jours_an:]
    rets = close_1a.pct_change().dropna()
    vol_ann = float(rets.std(ddof=1) * math.sqrt(jours_an) * 100.0) if len(rets) >= 20 else None
    dd_max = float(((close_1a / close_1a.cummax()) - 1.0).min() * 100.0) if len(close_1a) >= 2 else None

    # ATR 14
    atr14_pct = None
    if {"High", "Low"}.issubset(df.columns) and len(df) >= 15:
        high = df["High"].astype(float)
        low = df["Low"].astype(float)
        prev_c = close.shift(1)
        tr = pd.concat([(high - low), (high - prev_c).abs(), (low - prev_c).abs()], axis=1).max(axis=1)
        atr14 = float(tr.iloc[-14:].mean())
        if _est_fini(atr14) and atr14 >= 0:
            atr14_pct = (atr14 / prix) * 100.0

    # Écart au plus haut 52 semaines
    if "High" in df.columns and df["High"].iloc[-jours_an:].notna().any():
        haut_52s = float(df["High"].iloc[-jours_an:].max())
    else:
        haut_52s = float(close_1a.max())
    ecart_52s = ((prix / haut_52s) - 1.0) * 100.0 if _est_fini(haut_52s) and haut_52s > 0 else None

    # Volume : n'écarter la dernière séance que si sa date est celle du jour ET la séance est ouverte
    vol_serie = pd.to_numeric(df["Volume"], errors="coerce") if "Volume" in df.columns else pd.Series(dtype=float)
    seance_incomplete = bool(len(df) >= 2 and date_prix >= today and (seance_en_cours or est_crypto))
    if seance_incomplete:
        df_vol = df.iloc[:-1]
        vol_pour_calc = vol_serie.iloc[:-1]
        alertes.append("Séance du jour incomplète : volume calculé sur la dernière séance clôturée.")
    else:
        df_vol = df
        vol_pour_calc = vol_serie

    volume_ratio = None
    volume_moyen_eur = None
    if len(vol_pour_calc) >= 2:
        v_ref = float(vol_pour_calc.iloc[-1])
        v_prec = vol_pour_calc.iloc[-21:-1]
        v_prec_valides = v_prec[v_prec > 0].dropna()
        if _est_fini(v_ref) and v_ref > 0 and len(v_prec_valides) >= 5:
            moy_20 = float(v_prec_valides.mean())
            if moy_20 > 0:
                volume_ratio = v_ref / moy_20
        else:
            alertes.append("Volume absent ou nul sur la période récente.")

        fenetre_20 = df_vol.iloc[-20:]
        v20 = pd.to_numeric(fenetre_20["Volume"], errors="coerce")
        if est_crypto:
            # Sur Yahoo Finance, le volume crypto est déjà exprimé dans la devise de cotation
            montants = v20.where(v20 > 0).dropna()
        else:
            montants = (fenetre_20["Close"].astype(float) * v20).where(v20 > 0).dropna()
        if len(montants) >= 5 and _est_fini(taux_eur):
            volume_moyen_eur = float(montants.mean()) * facteur_devise * float(taux_eur)
    else:
        alertes.append("Historique insuffisant pour le calcul du volume.")

    if vol_ann is not None and vol_ann > VOLATILITE_ABERRANTE_PCT:
        alertes.append(f"Cours Yahoo probablement erronés (volatilité de {vol_ann:.0f} %) : ne pas s'y fier.")
    elif vol_ann is not None and vol_ann > 60:
        alertes.append(f"Forte volatilité annuelle ({vol_ann:.1f} %).")
    if r1m is not None and r1m > 25:
        alertes.append(f"Forte hausse déjà réalisée sur 1 mois (+{r1m:.1f} %).")
    if volume_moyen_eur is not None and volume_moyen_eur < 100_000:
        alertes.append(f"Faible liquidité ({volume_moyen_eur:,.0f} €/jour en moyenne).")

    return {
        "ok": True,
        "prix": _arrondir(prix, 4),
        "date_prix": date_prix.isoformat(),
        "age_jours": int(age_jours),
        "perime": bool(perime),
        "prix_eur": _arrondir(prix_eur, 4),
        "rendement_1m_pct": _arrondir(r1m, 2),
        "rendement_3m_pct": _arrondir(r3m, 2),
        "rendement_12m_pct": _arrondir(r12m, 2),
        "volatilite_annuelle_pct": _arrondir(vol_ann, 2),
        "drawdown_max_1a_pct": _arrondir(dd_max, 2),
        "atr14_pct": _arrondir(atr14_pct, 2),
        "volume_ratio": _arrondir(volume_ratio, 2),
        "volume_moyen_eur": _arrondir(volume_moyen_eur, 2),
        "ecart_plus_haut_52s_pct": _arrondir(ecart_52s, 2),
        "alertes": alertes,
    }


def calculer_objectif(df: pd.DataFrame, atr14_pct: float | None, seances: int, frais_pct: float = 0.0) -> dict[str, Any] | None:
    """Prix à atteindre pour gagner 2 fois la perte au stop, et ce que le titre a fait dans le passé (fonction pure).

    `frais_pct` : aller-retour en % de la mise. Gain net = 2 x perte nette, donc gain - f = 2 x (stop + f)."""
    if not _est_fini(atr14_pct) or atr14_pct <= 0 or not {"High", "Low"}.issubset(df.columns):
        return None
    frais = frais_pct / 100
    stop = STOP_ATR * atr14_pct / 100
    gain = 2 * stop + 3 * frais
    close, haut, bas = (df[c].astype(float).to_numpy() for c in ("Close", "High", "Low"))
    issues, resultats = {"objectif": 0, "stop": 0, "aucun": 0}, 0.0
    for i in range(len(close) - seances):
        touche_bas = bas[i + 1:i + 1 + seances] <= close[i] * (1 - stop)
        touche_haut = haut[i + 1:i + 1 + seances] >= close[i] * (1 + gain)
        j_bas = touche_bas.argmax() if touche_bas.any() else seances
        j_haut = touche_haut.argmax() if touche_haut.any() else seances
        # Les deux le même jour : l'ordre est inconnu, on compte le stop.
        issue = "aucun" if j_bas == j_haut == seances else "objectif" if j_haut < j_bas else "stop"
        issues[issue] += 1
        resultats += {"objectif": gain, "stop": -stop, "aucun": close[i + seances] / close[i] - 1}[issue] - frais
    departs = sum(issues.values())
    passe = {f"{k}_pct": round(100 * v / departs) for k, v in issues.items()} if departs >= DEPARTS_MIN else None
    return {
        "objectif_prix": _arrondir(close[-1] * (1 + gain), 4),
        "hausse_necessaire_pct": _arrondir(gain * 100, 1),
        "delai": "3 mois",
        "frais_compris": frais > 0,
        "passe_2_ans": passe,
        "resultat_moyen_passe_pct": _arrondir(100 * resultats / departs, 1) if passe else None,
        # 300 caractères au plus, sinon la fin n'arrive pas aux IA (backend.reunion.reduire).
        "note": ("Frais déjà comptés, ne les retire pas. " if frais > 0 else "Hors frais. ") + "Pas une prévision. "
                "passe_2_ans : première issue atteinte en 3 mois, pour un achat fait chaque jour passé. "
                "resultat_moyen_passe_pct : gain ou perte moyens de ces achats ; un saut de prix ferait pire.",
    }


def calculer_score_scan(
    volume_ratio: float | None,
    rendement_1m_pct: float | None,
    capitalisation: float | None,
) -> tuple[float, list[str], list[str]]:
    """Score transparent : favorise un volume anormal SANS hausse déjà faite (>25% sur 1m = malus)."""
    score = 0.0
    raisons: list[str] = []
    alertes: list[str] = []

    if volume_ratio is not None and _est_fini(volume_ratio):
        pts_vol = min(max(volume_ratio - 1.0, 0.0) * 25.0, 60.0)
        score += pts_vol
        raisons.append(f"Volume x{volume_ratio:.2f} (+{pts_vol:.1f} pts)")
    else:
        alertes.append("Ratio de volume indisponible.")

    if rendement_1m_pct is not None and _est_fini(rendement_1m_pct):
        if -10.0 <= rendement_1m_pct <= 15.0:
            score += 20.0
            raisons.append(f"Hausse 1m modérée {rendement_1m_pct:+.1f} % (+20.0 pts)")
        elif 15.0 < rendement_1m_pct <= 25.0:
            score += 5.0
            raisons.append(f"Hausse 1m entamée {rendement_1m_pct:+.1f} % (+5.0 pts)")
        elif rendement_1m_pct > 25.0:
            score -= 30.0
            raisons.append(f"Malus hausse 1m {rendement_1m_pct:+.1f} % > 25 % (-30.0 pts)")
            alertes.append("Hausse déjà forte sur 1 mois (> 25 %).")
        else:
            score -= 10.0
            raisons.append(f"Baisse 1m {rendement_1m_pct:+.1f} % (-10.0 pts)")
            alertes.append("Tendance baissière sur 1 mois (< -10 %).")

    if capitalisation is not None and _est_fini(capitalisation):
        if capitalisation <= 2_000_000_000:
            score += 10.0
            raisons.append("Petite capitalisation <= 2 Md (+10.0 pts)")
        else:
            score += 5.0
            raisons.append("Capitalisation moyenne 2-20 Md (+5.0 pts)")

    return round(score, 2), raisons, alertes


def calculer_mise(
    montant: float,
    prix: float | None,
    atr14_pct: float | None,
    frais: float = 1.0,
    devise: str | None = "EUR",
    prix_eur: float | None = None,
    perime: bool = False,
) -> dict[str, Any]:
    """Dimensionne une mise avec stop à 2,5 ATR et perte au stop (frais inclus) <= 20 % du montant."""
    if not _est_fini(montant) or montant <= 0:
        return {"ok": False, "erreur": "Le montant doit être strictement positif."}
    if not _est_fini(frais) or frais < 0:
        return {"ok": False, "erreur": "Les frais doivent être positifs ou nuls."}
    if perime:
        return {"ok": False, "erreur": "Prix périmé : calcul de mise refusé."}
    if not _est_fini(prix) or prix <= 0:
        return {"ok": False, "erreur": "Prix indisponible ou invalide."}
    if not _est_fini(atr14_pct) or atr14_pct <= 0:
        return {"ok": False, "erreur": "ATR 14 indisponible : impossible de calculer le stop."}

    frais_ar = 2.0 * float(frais)
    plafond_perte = 0.20 * float(montant)
    if frais_ar >= plafond_perte:
        return {
            "ok": False,
            "erreur": f"Frais aller-retour ({frais_ar:.2f}) >= 20 % du montant ({plafond_perte:.2f}).",
        }

    atr14 = float(prix) * (float(atr14_pct) / 100.0)
    stop_prix = max(0.0, float(prix) - STOP_ATR * atr14)
    stop_pct = ((float(prix) - stop_prix) / float(prix)) * 100.0

    mise_max = (plafond_perte - frais_ar) / (stop_pct / 100.0)
    mise_eur = min(float(montant), mise_max)
    perte_au_stop = mise_eur * (stop_pct / 100.0) + frais_ar
    perte_max = mise_eur + frais_ar
    frais_pct = (frais_ar / mise_eur) * 100.0 if mise_eur > 0 else 0.0

    alertes: list[str] = []
    if mise_eur < float(montant) - 1e-6:
        alertes.append(
            f"Mise réduite de {montant:.2f} à {mise_eur:.2f} pour plafonner la perte au stop à 20 % ({plafond_perte:.2f})."
        )
    if frais_pct > 2.0:
        alertes.append(f"Frais aller-retour élevés ({frais_pct:.2f} % > 2 % de la mise).")
    alertes.append("Un stop ne protège pas contre un saut de prix (gap à l'ouverture).")

    return {
        "ok": True,
        "devise": devise,
        "prix": _arrondir(prix, 4),
        "prix_eur": _arrondir(prix_eur, 4),
        "mise_eur": _arrondir(mise_eur, 2),
        "frais_aller_retour_eur": _arrondir(frais_ar, 2),
        "frais_pct": _arrondir(frais_pct, 2),
        "stop_prix": _arrondir(stop_prix, 4),
        "stop_pct": _arrondir(stop_pct, 2),
        "perte_au_stop_eur": _arrondir(perte_au_stop, 2),
        "perte_max_eur": _arrondir(perte_max, 2),
        "alertes": alertes,
    }


def _prix_proche(serie: pd.Series, cible: pd.Timestamp, max_jours: int = 5) -> float | None:
    """Première valeur valide à la date cible ou dans les max_jours calendaires suivants."""
    pos = serie.index.searchsorted(cible)
    if pos >= len(serie):
        return None
    dt = serie.index[pos]
    if (dt - cible).days > max_jours:
        return None
    val = float(serie.iloc[pos])
    return val if _est_fini(val) and val > 0 else None


def simuler_backtest_titre(
    df: pd.DataFrame,
    iwda_df: pd.DataFrame | None = None,
    horizon: int = 21,
    frais_ar_pct: float = FRAIS_BACKTEST_AR_PCT,
) -> list[dict[str, Any]]:
    """Simule la règle sur un titre sans aucune fuite du futur : signal clôture t -> achat ouverture t+1."""
    if df.empty or not {"Open", "Close", "Volume"}.issubset(df.columns) or len(df) < 52 + horizon:
        return []

    opens = df["Open"].astype(float)
    closes = df["Close"].astype(float)
    vols = pd.to_numeric(df["Volume"], errors="coerce")
    dates = df.index

    iwda_open = iwda_df["Open"].astype(float).dropna() if iwda_df is not None and "Open" in iwda_df.columns else None
    iwda_close = iwda_df["Close"].astype(float).dropna() if iwda_df is not None and "Close" in iwda_df.columns else None

    trades: list[dict[str, Any]] = []
    t = 49
    limite_t = len(df) - horizon - 2

    while t <= limite_t:
        vol_t = float(vols.iloc[t])
        vol_prec = vols.iloc[t - 20 : t]
        if not _est_fini(vol_t) or vol_t <= 0 or vol_prec.isna().any():
            t += 1
            continue
        moy_vol = float(vol_prec.mean())
        if moy_vol <= 0 or (vol_t / moy_vol) <= 2.0:
            t += 1
            continue

        close_t = float(closes.iloc[t])
        sma50 = float(closes.iloc[t - 49 : t + 1].mean())
        close_1m = float(closes.iloc[t - 21])
        if not (_est_fini(close_t) and _est_fini(sma50) and _est_fini(close_1m)) or close_1m <= 0:
            t += 1
            continue

        r1m = (close_t / close_1m - 1.0) * 100.0
        if not (close_t > sma50 and r1m < 25.0):
            t += 1
            continue

        t_entree = t + 1
        t_sortie = t_entree + horizon
        prix_entree = float(opens.iloc[t_entree])
        prix_sortie = float(closes.iloc[t_sortie])
        if not (_est_fini(prix_entree) and _est_fini(prix_sortie)) or prix_entree <= 0 or prix_sortie <= 0:
            t += 1
            continue

        rendement_pct = ((prix_sortie / prix_entree) - 1.0) * 100.0 - frais_ar_pct
        monde_pct = None
        if iwda_open is not None and iwda_close is not None and not iwda_open.empty:
            p_in = _prix_proche(iwda_open, dates[t_entree])
            p_out = _prix_proche(iwda_close, dates[t_sortie])
            if p_in is not None and p_out is not None:
                monde_pct = ((p_out / p_in) - 1.0) * 100.0

        trades.append({
            "date_signal": dates[t].date().isoformat(),
            "date_entree": dates[t_entree].date().isoformat(),
            "prix_entree": round(prix_entree, 4),
            "date_sortie": dates[t_sortie].date().isoformat(),
            "prix_sortie": round(prix_sortie, 4),
            "rendement_pct": rendement_pct,
            "monde_pct": monde_pct,
        })
        t = t_sortie + 1

    return trades


def agreger_backtest(
    trades: list[dict[str, Any]],
    sources_en_erreur: list[str] | None = None,
) -> dict[str, Any]:
    """Agrège les résultats de backtest (fonction pure)."""
    limites = [
        "Biais du survivant : liste fixe d'actions encore cotées ou connues a posteriori, même en incluant des perdantes.",
        "Teste uniquement cette règle mécanique (volume > 2x, clôture > MM50, hausse 1m < 25 %), pas le jugement des agents.",
        f"Frais simulés à {FRAIS_BACKTEST_AR_PCT:.2f} % aller-retour (2 € sur 150 €) ; hors glissement (slippage), change et fiscalité.",
    ]
    nb = len(trades)
    if nb == 0:
        return {
            "ok": True,
            "nb_trades": 0,
            "rendement_moyen_pct": None,
            "rendement_median_pct": None,
            "taux_gagnants_pct": None,
            "pire_trade_pct": None,
            "monde_moyen_pct": None,
            "ecart_moyen_pct": None,
            "sources_en_erreur": sources_en_erreur or [],
            "limites": limites,
        }

    rends = [t["rendement_pct"] for t in trades]
    monde_vals = [t["monde_pct"] for t in trades if t.get("monde_pct") is not None]
    moy = statistics.fmean(rends)
    med = statistics.median(rends)
    taux_g = (sum(1 for r in rends if r > 0) / nb) * 100.0
    pire = min(rends)
    monde_moy = statistics.fmean(monde_vals) if monde_vals else None
    ecart = (moy - monde_moy) if monde_moy is not None else None

    return {
        "ok": True,
        "nb_trades": nb,
        "rendement_moyen_pct": _arrondir(moy, 2),
        "rendement_median_pct": _arrondir(med, 2),
        "taux_gagnants_pct": _arrondir(taux_g, 2),
        "pire_trade_pct": _arrondir(pire, 2),
        "monde_moyen_pct": _arrondir(monde_moy, 2),
        "ecart_moyen_pct": _arrondir(ecart, 2),
        "sources_en_erreur": sources_en_erreur or [],
        "limites": limites,
    }


def _obtenir_taux(devise: str | None, taux_par_devise: dict[str, float | None] | None) -> float | None:
    if not devise:
        return None
    if devise == "EUR":
        return 1.0
    if taux_par_devise is None:
        return None
    taux = taux_par_devise.get(devise)
    if taux is None:
        taux = taux_par_devise.get(SOUS_UNITES_DEVISE.get(devise, devise))
    return float(taux) if _est_fini(taux) and taux > 0 else None


def _taux_vers_eur(devise: str | None, cache: dict[str, float | None] | None = None) -> float | None:
    if not devise:
        return None
    if devise == "EUR":
        return 1.0
    code = SOUS_UNITES_DEVISE.get(devise, devise)
    if cache is not None and code in cache:
        return cache[code]

    taux = None
    try:
        hist = yf.Ticker(f"{code}EUR=X").history(period="5d", auto_adjust=True, timeout=TIMEOUT_RESEAU)
        df = extraire_serie_ticker(hist)
        if not df.empty:
            val = float(df["Close"].iloc[-1])
            if _est_fini(val) and val > 0:
                taux = val
    except Exception as exc:
        print(f"Avertissement taux {code}EUR=X : {exc}", file=sys.stderr)

    if cache is not None:
        cache[code] = taux
    return taux


def _extraire_prochains_resultats(ticker_obj: yf.Ticker, info: dict[str, Any]) -> str | None:
    for cle in ("earningsTimestampStart", "earningsTimestamp"):
        ts = info.get(cle)
        if _est_fini(ts) and ts > 0:
            dt = datetime.fromtimestamp(float(ts), tz=timezone.utc).date()
            if dt >= date.today():
                return dt.isoformat()
    try:
        cal = ticker_obj.calendar
        if isinstance(cal, dict):
            dates_res = cal.get("Earnings Date")
            if isinstance(dates_res, list) and dates_res:
                d0 = dates_res[0]
                if isinstance(d0, datetime):
                    return d0.date().isoformat()
                if isinstance(d0, date):
                    return d0.isoformat()
    except Exception:
        pass
    return None


def snapshot(ticker: str, montant: float | None = None) -> dict[str, Any]:
    """Récupère les indicateurs complets d'un ticker sans jamais lever ni quitter. Avec un montant, l'objectif couvre les frais."""
    if not ticker or not isinstance(ticker, str) or not ticker.strip():
        return {"ok": False, "erreur": "Ticker manquant."}
    sym = ticker.strip().upper()
    try:
        t = yf.Ticker(sym)
        hist = t.history(period="2y", auto_adjust=True, timeout=TIMEOUT_RESEAU)
        df = extraire_serie_ticker(hist)
        if df.empty:
            return {"ok": False, "erreur": f"Aucune donnée historique pour {sym}."}

        info: dict[str, Any] = {}
        try:
            raw_info = t.info
            if isinstance(raw_info, dict):
                info = raw_info
        except Exception as exc:
            print(f"Avertissement info {sym} : {exc}", file=sys.stderr)

        qtype = info.get("quoteType")
        est_crypto = (qtype == "CRYPTOCURRENCY") or ("-EUR" in sym or "-USD" in sym)
        devise = info.get("currency")
        taux_eur = _taux_vers_eur(devise)
        seance_en_cours = info.get("marketState") == "REGULAR"

        metriques = calculer_metriques_historique(
            df,
            est_crypto=est_crypto,
            seance_en_cours=seance_en_cours,
            taux_eur=taux_eur,
            devise=devise,
        )
        if not metriques.get("ok"):
            return metriques

        prochains = None if est_crypto else _extraire_prochains_resultats(t, info)
        if prochains:
            try:
                jours_res = (date.fromisoformat(prochains) - date.today()).days
                if 0 <= jours_res <= 14:
                    metriques["alertes"].append(f"Publication de résultats proche ({prochains}).")
            except ValueError:
                pass

        prevue = calculer_mise(montant, metriques["prix"], metriques["atr14_pct"]) if montant is not None else {}
        # Même variation du prix sur 52 semaines que Radar, hors dividendes.
        variation_1an = info.get("52WeekChange")
        return {
            "ok": True,
            "ticker": sym,
            "nom": info.get("longName") or info.get("shortName") or sym,
            "type": qtype,
            "secteur": info.get("sector"),
            "activite": (info.get("longBusinessSummary") or info.get("description") or "")[:300] or None,
            "devise": devise,
            "prix": metriques["prix"],
            "date_prix": metriques["date_prix"],
            "age_jours": metriques["age_jours"],
            "perime": metriques["perime"],
            "prix_eur": metriques["prix_eur"],
            "capitalisation": info.get("marketCap"),
            "rendement_1m_pct": metriques["rendement_1m_pct"],
            "rendement_3m_pct": metriques["rendement_3m_pct"],
            "rendement_12m_pct": _arrondir(variation_1an * 100) if _est_fini(variation_1an) else metriques["rendement_12m_pct"] if est_crypto else None,
            "volatilite_annuelle_pct": metriques["volatilite_annuelle_pct"],
            "drawdown_max_1a_pct": metriques["drawdown_max_1a_pct"],
            "atr14_pct": metriques["atr14_pct"],
            "volume_ratio": metriques["volume_ratio"],
            "courbe": [_arrondir(float(v), 4) for v in df["Close"].iloc[-126:].iloc[::-3][::-1]],  # six mois, pour l'écran de la salle
            "volume_moyen_eur": metriques["volume_moyen_eur"],
            "ecart_plus_haut_52s_pct": metriques["ecart_plus_haut_52s_pct"],
            "objectif_2x": calculer_objectif(df, metriques["atr14_pct"], 90 if est_crypto else 63, prevue.get("frais_pct") or 0.0),
            "prochains_resultats": prochains,
            "alertes": metriques["alertes"],
        }
    except Exception as exc:
        return {"ok": False, "erreur": f"Erreur lors du snapshot de {sym} : {exc}"}


def normaliser_nom_entreprise(nom: str | None, fallback: str) -> str:
    """Clé canonique d'entreprise pour dédoublonner ses cotations multiples."""
    if not nom:
        return fallback.upper()
    s = nom.lower()
    s = re.sub(r"\b(?:class|cl)\.?\s+[a-z]\b", " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    mots = s.split()
    while len(mots) > 1 and mots[-1] in SUFFIXES_SOCIETE:
        mots.pop()
    cle = " ".join(mots)
    return cle if len(cle) >= 3 else fallback.upper()


def _liquidite_quote_eur(q: dict[str, Any], taux_par_devise: dict[str, float | None] | None = None) -> float:
    prix = q.get("regularMarketPrice")
    devise = q.get("currency")
    taux = _obtenir_taux(devise, taux_par_devise)
    if taux is None or not _est_fini(prix) or prix <= 0:
        return 0.0
    prix_unite = float(prix) * (0.01 if devise in SOUS_UNITES_DEVISE else 1.0)
    vol = (
        q.get("averageDailyVolume3Month")
        or q.get("averageDailyVolume10Day")
        or q.get("regularMarketVolume")
        or 0.0
    )
    if not _est_fini(vol) or vol <= 0:
        return 0.0
    return prix_unite * float(vol) * taux


def paginer_screener(
    nom_source: str,
    requete: Any,
    fetch_fn: Any = None,
    taille_page: int = TAILLE_PAGE_SCAN,
    paginer_tout: bool = True,
) -> tuple[list[dict[str, Any]], int, list[str]]:
    """Parcourt un screener Yahoo par pages (size=250, offset=...) et renvoie (quotes, total_annonce, erreurs)."""
    appel = fetch_fn or yf.screen
    toutes_quotes: list[dict[str, Any]] = []
    erreurs: list[str] = []
    total_annonce = 0

    if isinstance(requete, str):
        try:
            res = appel(requete, count=taille_page)
            quotes = res.get("quotes", []) if isinstance(res, dict) else []
            total = res.get("total") if isinstance(res, dict) else None
            total_annonce = int(total) if isinstance(total, int) else len(quotes)
            toutes_quotes.extend(quotes)
        except Exception as exc:
            erreurs.append(f"{nom_source}: {exc}")
            print(f"Avertissement screener {nom_source} : {exc}", file=sys.stderr)
        return toutes_quotes, total_annonce, erreurs

    offset = 0
    total_connu: int | None = None
    while True:
        try:
            res = appel(requete, size=taille_page, offset=offset)
        except Exception as exc:
            erreurs.append(f"{nom_source} (offset={offset}): {exc}")
            print(f"Avertissement screener {nom_source} (offset={offset}) : {exc}", file=sys.stderr)
            break
        quotes = res.get("quotes", []) if isinstance(res, dict) else []
        if total_connu is None and isinstance(res, dict) and isinstance(res.get("total"), int):
            total_connu = int(res["total"])
        if not quotes:
            break
        toutes_quotes.extend(quotes)
        offset += len(quotes)
        if not paginer_tout:
            break
        if total_connu is not None and offset >= total_connu:
            break
        if len(quotes) < taille_page:
            break

    total_annonce = total_connu if total_connu is not None else len(toutes_quotes)
    return toutes_quotes, total_annonce, erreurs


def filtrer_et_dedoublonner_quotes(
    quotes: list[dict[str, Any]],
    taux_par_devise: dict[str, float | None] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Filtre capitalisation/prix en euros et dédoublonne les cotations multiples en gardant la plus liquide."""
    ecartes: dict[str, int] = {"devise_indisponible": 0, "hors_cap": 0, "prix_bas": 0, "doublon_cotation": 0}
    par_entreprise: dict[str, tuple[tuple[float, float, int], dict[str, Any]]] = {}

    for q in quotes:
        sym = q.get("symbol")
        if not sym:
            continue
        devise = q.get("currency")
        taux = _obtenir_taux(devise, taux_par_devise)
        if taux is None:
            ecartes["devise_indisponible"] += 1
            continue
        cap = q.get("marketCap")
        cap_eur = float(cap) * taux if _est_fini(cap) else None
        if cap_eur is None or not (100_000_000 <= cap_eur <= 20_000_000_000):
            ecartes["hors_cap"] += 1
            continue
        prix = q.get("regularMarketPrice")
        facteur = 0.01 if devise in SOUS_UNITES_DEVISE else 1.0
        prix_eur = float(prix) * facteur * taux if _est_fini(prix) else None
        if prix_eur is None or prix_eur < 1.0:
            ecartes["prix_bas"] += 1
            continue

        q_eur = {**q, "capitalisation_eur": cap_eur, "prix_eur": prix_eur}
        nom = q.get("longName") or q.get("shortName") or q.get("displayName") or sym
        cle = normaliser_nom_entreprise(nom, sym)
        liq = _liquidite_quote_eur(q_eur, taux_par_devise)
        vol_3m = float(q.get("averageDailyVolume3Month") or 0.0) if _est_fini(q.get("averageDailyVolume3Month")) else 0.0
        rang = (liq, vol_3m, 0 if "." not in sym else -1)

        if cle in par_entreprise:
            ecartes["doublon_cotation"] += 1
            rang_existant, q_existant = par_entreprise[cle]
            if rang > rang_existant:
                if not q_eur.get("secteur_resolu") and q_existant.get("secteur_resolu"):
                    q_eur = {**q_eur, "secteur_resolu": q_existant["secteur_resolu"]}
                par_entreprise[cle] = (rang, q_eur)
            elif not q_existant.get("secteur_resolu") and q_eur.get("secteur_resolu"):
                par_entreprise[cle] = (rang_existant, {**q_existant, "secteur_resolu": q_eur["secteur_resolu"]})
        else:
            par_entreprise[cle] = (rang, q_eur)

    return [item[1] for item in par_entreprise.values()], ecartes


def preselectionner_quotes(
    quotes: list[dict[str, Any]],
    max_titres: int = MAX_HISTORIQUES_SCAN,
    taux_par_devise: dict[str, float | None] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Présélectionne au plus max_titres à partir des champs déjà présents dans les réponses screener."""
    ecartes: dict[str, int] = {"liquidite_pre": 0, "hors_preselection": 0}
    notes: list[tuple[tuple[float, float, str], dict[str, Any]]] = []

    for q in quotes:
        sym = str(q.get("symbol") or "")
        vol_jour = q.get("regularMarketVolume")
        vol_moy = q.get("averageDailyVolume3Month") or q.get("averageDailyVolume10Day")
        liq = _liquidite_quote_eur(q, taux_par_devise)
        if _est_fini(vol_moy) and vol_moy > 0 and liq > 0 and liq < 100_000:
            ecartes["liquidite_pre"] += 1
            continue

        ratio_pre = 0.0
        if _est_fini(vol_jour) and vol_jour > 0 and _est_fini(vol_moy) and vol_moy > 0:
            ratio_pre = float(vol_jour) / float(vol_moy)

        var_jour = q.get("regularMarketChangePercent")
        bonus_var = 0.0
        if _est_fini(var_jour):
            if -5.0 <= var_jour <= 15.0:
                bonus_var = 0.3
            elif var_jour > 25.0 or var_jour < -15.0:
                bonus_var = -0.5

        score_pre = min(ratio_pre, 10.0) + bonus_var
        notes.append(((score_pre, liq, sym), q))

    notes.sort(key=lambda item: item[0], reverse=True)
    if len(notes) > max_titres:
        ecartes["hors_preselection"] = len(notes) - max_titres
    return [item[1] for item in notes[:max_titres]], ecartes


def _requetes_scan() -> list[tuple[str, Any, str | None]]:
    eq = yf.EquityQuery
    cap_filtre = eq("btwn", ["intradaymarketcap", 100_000_000, 20_000_000_000])
    prix_filtre = eq("gte", ["intradayprice", 1])
    requetes: list[tuple[str, Any, str | None]] = [(nom, nom, None) for nom in SCREENERS_PREDEFINIS]
    requetes.extend([
        ("eq_us_tech", eq("and", [eq("eq", ["region", "us"]), eq("eq", ["sector", "Technology"]), cap_filtre, prix_filtre]), "Technology"),
        ("eq_us_sante", eq("and", [eq("eq", ["region", "us"]), eq("eq", ["sector", "Healthcare"]), cap_filtre, prix_filtre]), "Healthcare"),
        ("eq_eu_tech", eq("and", [eq("is-in", ["region", *REGIONS_EUROPE]), eq("eq", ["sector", "Technology"]), cap_filtre, prix_filtre]), "Technology"),
        ("eq_eu_sante", eq("and", [eq("is-in", ["region", *REGIONS_EUROPE]), eq("eq", ["sector", "Healthcare"]), cap_filtre, prix_filtre]), "Healthcare"),
    ])
    return requetes


def est_fonds(info: dict[str, Any]) -> bool:
    """Fonds coté : gestion d'actifs sans salarié (BlackRock en déclare, un fonds non)."""
    return str(info.get("industry") or "").startswith("Asset Management") and not info.get("fullTimeEmployees")


def scan(limite: int = 10) -> dict[str, Any]:
    """Scanne tout l'univers des screeners Yahoo + EquityQuery et classe les candidats (sans lever ni quitter)."""
    if not isinstance(limite, int) or limite <= 0:
        return {"ok": False, "erreur": "La limite doit être un entier strictement positif."}

    sources_en_erreur: list[str] = []
    toutes_quotes: list[dict[str, Any]] = []
    total_annonce = 0

    for nom_source, requete, secteur_defaut in _requetes_scan():
        quotes_src, total_src, errs_src = paginer_screener(nom_source, requete)
        total_annonce += total_src
        sources_en_erreur.extend(errs_src)
        for q in quotes_src:
            secteur = q.get("sector") or q.get("sectorDisp") or secteur_defaut
            toutes_quotes.append({**q, "secteur_resolu": secteur})

    recus = len(toutes_quotes)
    ecartes: dict[str, int] = {}

    if not toutes_quotes:
        couverture_vide = {
            "total_annonce": total_annonce,
            "recus": 0,
            "apres_filtres": 0,
            "historiques_demandes": 0,
            "historiques_recus": 0,
            "ecartes": {},
        }
        return {
            "ok": len(sources_en_erreur) == 0,
            "date": date.today().isoformat(),
            "candidats": [],
            "couverture": couverture_vide,
            "sources_en_erreur": sources_en_erreur,
            **({"erreur": "Toutes les sources de scan ont échoué."} if sources_en_erreur else {}),
        }

    # Pré-chargement des quelques taux de change présents dans l'univers (une requête par devise)
    taux_cache: dict[str, float | None] = {}
    for devise in {q.get("currency") for q in toutes_quotes if q.get("currency")}:
        code = SOUS_UNITES_DEVISE.get(devise, devise)
        if code not in taux_cache:
            taux_cache[code] = _taux_vers_eur(devise, taux_cache)

    uniques, ec_dedup = filtrer_et_dedoublonner_quotes(toutes_quotes, taux_cache)
    ecartes.update(ec_dedup)
    apres_filtres = len(uniques)

    selection, ec_pre = preselectionner_quotes(uniques, max_titres=MAX_HISTORIQUES_SCAN, taux_par_devise=taux_cache)
    for k, v in ec_pre.items():
        ecartes[k] = ecartes.get(k, 0) + v

    series_par_ticker: dict[str, pd.DataFrame] = {}
    tickers_demandes = [str(q["symbol"]) for q in selection]

    lots = [tickers_demandes[i : i + LOT_TELECHARGEMENT_SCAN] for i in range(0, len(tickers_demandes), LOT_TELECHARGEMENT_SCAN)]
    for num, lot in enumerate([*lots, None], 1):
        if lot is None:  # Yahoo perd parfois des connexions : une seule seconde tentative
            lot = [t for t in tickers_demandes if t not in series_par_ticker]
            if not lot:
                break
        try:
            raw = yf.download(
                lot,
                period="3mo",
                group_by="ticker",
                auto_adjust=True,
                threads=4,
                progress=False,
                timeout=TIMEOUT_RESEAU,
            )
            for sym in lot:
                df = extraire_serie_ticker(raw, sym)
                if not df.empty:
                    series_par_ticker[sym] = df
        except Exception as exc:
            sources_en_erreur.append(f"lot_historique_{num}: {exc}")
            print(f"Avertissement téléchargement lot {num} : {exc}", file=sys.stderr)

    historiques_recus = 0
    candidats: list[dict[str, Any]] = []

    for q in selection:
        sym = str(q["symbol"])
        df = series_par_ticker.get(sym)
        if df is None or df.empty:
            ecartes["historique_manquant"] = ecartes.get("historique_manquant", 0) + 1
            sources_en_erreur.append(f"{sym}: historique manquant")
            continue
        historiques_recus += 1
        if len(df) < 22:
            ecartes["historique_court"] = ecartes.get("historique_court", 0) + 1
            continue

        devise = q.get("currency")
        taux = _obtenir_taux(devise, taux_cache)
        m = calculer_metriques_historique(
            df,
            est_crypto=False,
            seance_en_cours=q.get("marketState") == "REGULAR",
            taux_eur=taux,
            devise=devise,
        )
        if not m.get("ok") or m["perime"]:
            ecartes["perime"] = ecartes.get("perime", 0) + 1
            continue
        if (m["volatilite_annuelle_pct"] or 0) > VOLATILITE_ABERRANTE_PCT:
            ecartes["cours_aberrants"] = ecartes.get("cours_aberrants", 0) + 1
            continue
        if m["volume_ratio"] is None:
            ecartes["volume_indisponible"] = ecartes.get("volume_indisponible", 0) + 1
            continue
        if m["volume_moyen_eur"] is not None and m["volume_moyen_eur"] < 200_000:
            ecartes["liquidite_insuffisante"] = ecartes.get("liquidite_insuffisante", 0) + 1
            continue
        if m["volume_ratio"] < 1.5:
            ecartes["volume_ratio_insuffisant"] = ecartes.get("volume_ratio_insuffisant", 0) + 1
            continue

        cap_eur = q.get("capitalisation_eur")
        score, raisons, alertes = calculer_score_scan(
            m["volume_ratio"],
            m["rendement_1m_pct"],
            cap_eur,
        )
        if score <= 0:
            ecartes["score_non_positif"] = ecartes.get("score_non_positif", 0) + 1
            continue

        for a in m["alertes"]:
            if a not in alertes:
                alertes.append(a)

        candidats.append({
            "ticker": sym,
            "nom": q.get("longName") or q.get("shortName") or sym,
            "secteur": q.get("secteur_resolu"),
            "devise": devise,
            "prix": m["prix"],
            "prix_eur": m["prix_eur"],
            "capitalisation": q.get("marketCap"),
            "capitalisation_eur": _arrondir(cap_eur, 0),
            "volume_ratio": m["volume_ratio"],
            "rendement_1m_pct": m["rendement_1m_pct"],
            "score": score,
            "raisons": raisons,
            "alertes": alertes,
        })

    candidats.sort(key=lambda c: (c["score"], c["volume_ratio"] or 0.0), reverse=True)

    # Les listes prédéfinies de Yahoo mêlent des fonds cotés aux entreprises, sans secteur
    retenus: list[dict[str, Any]] = []
    for c in candidats:
        if len(retenus) == limite:
            break
        if not c["secteur"]:
            try:
                info = yf.Ticker(c["ticker"]).info
            except Exception as exc:
                sources_en_erreur.append(f"{c['ticker']}: secteur non vérifié ({exc})")
                c["alertes"].append("Secteur non vérifié : peut être un fonds et non une entreprise.")
            else:
                if est_fonds(info):
                    ecartes["fonds"] = ecartes.get("fonds", 0) + 1
                    continue
                c["secteur"] = info.get("sector")
        retenus.append(c)

    return {
        "ok": True,
        "date": date.today().isoformat(),
        "candidats": retenus,
        "couverture": {
            "total_annonce": total_annonce,
            "recus": recus,
            "apres_filtres": apres_filtres,
            "historiques_demandes": len(tickers_demandes),
            "historiques_recus": historiques_recus,
            "ecartes": {k: v for k, v in ecartes.items() if v > 0},
        },
        "sources_en_erreur": sources_en_erreur,
    }


def mise(montant: float, ticker: str, frais: float = 1.0) -> dict[str, Any]:
    """Calcule la mise et le stop à 2,5 ATR pour un ticker."""
    if not _est_fini(montant) or montant <= 0:
        return {"ok": False, "erreur": "Le montant doit être strictement positif."}
    if not _est_fini(frais) or frais < 0:
        return {"ok": False, "erreur": "Les frais doivent être positifs ou nuls."}

    snap = snapshot(ticker)
    if not snap.get("ok"):
        return snap

    res = calculer_mise(
        montant=montant,
        prix=snap["prix"],
        atr14_pct=snap["atr14_pct"],
        frais=frais,
        devise=snap["devise"],
        prix_eur=snap["prix_eur"],
        perime=snap["perime"],
    )
    if res.get("ok"):
        res["ticker"] = snap["ticker"]
    return res


def backtest() -> dict[str, Any]:
    """Backtest sur 10 ans (~30 actions US/Europe) comparé à l'ETF Monde IWDA.AS."""
    tickers = list(dict.fromkeys([*UNIVERS_BACKTEST, BENCHMARK_MONDE]))
    sources_en_erreur: list[str] = []
    try:
        raw = yf.download(
            tickers,
            period="10y",
            group_by="ticker",
            auto_adjust=True,
            threads=4,
            progress=False,
            timeout=TIMEOUT_RESEAU,
        )
    except Exception as exc:
        return {"ok": False, "erreur": f"Échec du téléchargement du backtest : {exc}"}

    iwda_df = extraire_serie_ticker(raw, BENCHMARK_MONDE)
    if iwda_df.empty:
        try:
            iwda_df = extraire_serie_ticker(
                yf.Ticker(BENCHMARK_MONDE).history(period="10y", auto_adjust=True, timeout=TIMEOUT_RESEAU)
            )
        except Exception:
            pass
    if iwda_df.empty:
        sources_en_erreur.append(f"{BENCHMARK_MONDE}: historique indisponible")

    tous_trades: list[dict[str, Any]] = []
    for sym in UNIVERS_BACKTEST:
        df = extraire_serie_ticker(raw, sym)
        if df.empty:
            sources_en_erreur.append(f"{sym}: historique indisponible")
            continue
        tous_trades.extend(simuler_backtest_titre(df, iwda_df=iwda_df))

    return agreger_backtest(tous_trades, sources_en_erreur=sources_en_erreur)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Outils marché : snapshot, scan, mise, backtest.")
    sub = parser.add_subparsers(dest="commande", required=True)

    p_snap = sub.add_parser("snapshot")
    p_snap.add_argument("ticker")
    p_snap.add_argument("--montant", type=float)

    p_scan = sub.add_parser("scan")
    p_scan.add_argument("--limite", type=int, default=10)

    p_mise = sub.add_parser("mise")
    p_mise.add_argument("montant", type=float)
    p_mise.add_argument("ticker")
    p_mise.add_argument("--frais", type=float, default=1.0)

    sub.add_parser("backtest")

    args = parser.parse_args(argv)
    if args.commande == "snapshot":
        res = snapshot(args.ticker, args.montant)
    elif args.commande == "scan":
        res = scan(limite=args.limite)
    elif args.commande == "mise":
        res = mise(montant=args.montant, ticker=args.ticker, frais=args.frais)
    else:
        res = backtest()

    _ecrire_json(res)
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
