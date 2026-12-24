"""Cours de marché récents pour Radar : repères mondiaux et actions les plus échangées, sans IA.

Yahoo Finance via yfinance, importé dans reperes() pour ne pas ralentir le démarrage.
Ne rend que des textes et des liens, et n'écrit aucun fichier."""

import math
import re
from datetime import datetime, timezone
from urllib.parse import quote

from backend.outils.veille import borner_texte

REPERES = [
    ("BZ=F", "Pétrole Brent", "dollars le baril"),
    ("NG=F", "Gaz naturel américain", "dollars"),
    ("GC=F", "Or", "dollars l'once"),
    ("^GSPC", "S&P 500 (États-Unis)", "points"),
    ("^IXIC", "Nasdaq (États-Unis)", "points"),
    ("^STOXX", "STOXX Europe 600", "points"),
    ("^N225", "Nikkei 225 (Japon)", "points"),
    ("^HSI", "Hang Seng (Hong Kong)", "points"),
    ("^TNX", "Taux américain à 10 ans", "%"),
    ("EURUSD=X", "Euro en dollars", "dollars"),
    ("JPY=X", "Dollar en yens", "yens"),
    ("BTC-USD", "Bitcoin", "dollars"),
]


def _nombre(x, decimales=2, signe=False):
    """Format français : virgule décimale, espace des milliers."""
    texte = f"{x:{'+' if signe else ''},.{decimales}f}"
    return texte.replace(",", " ").replace(".", ",")


def _fini(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _url(symbole):
    return "https://finance.yahoo.com/quote/" + quote(symbole, safe="")


def _variation(unite, avant, apres):
    if unite == "%":  # un taux se compare en points, pas en pourcentage de pourcentage
        return f"{_nombre(apres - avant, 2, True)} point"
    return f"{_nombre((apres / avant - 1) * 100, 1, True)} %"


def phrase(nom, unite, serie):
    """Texte d'un cours ; serie = clôtures indexées par date. None si moins de 2 valeurs."""
    valeurs = serie[[_fini(v) and v > 0 for v in serie.tolist()]]
    if len(valeurs) < 2:
        return None
    dernier = valeurs.iloc[-1]
    decimales = 4 if unite == "dollars" and abs(dernier) < 2 else 2  # change : EURUSD
    morceaux = [f"{_variation(unite, valeurs.iloc[-2], dernier)} sur une séance"]
    if len(valeurs) >= 6:
        morceaux.append(f"{_variation(unite, valeurs.iloc[-6], dernier)} sur cinq séances")
    jour = valeurs.index[-1].strftime("%Y-%m-%d")
    return f"{nom} : {_nombre(dernier, decimales)} {unite} le {jour}, {', '.join(morceaux)}."


def mouvements(quotes):
    """Cinq plus fortes variations parmi les actions du screener ; les entrées malformées sont ignorées."""
    retenus = []
    for q in quotes:
        try:
            nom = borner_texte(q["shortName"])
            if q["quoteType"] != "EQUITY" or not nom or not re.fullmatch(r"[A-Z0-9.=^-]{1,15}", q["symbol"]):
                continue
            if not (_fini(q["regularMarketPrice"]) and _fini(q["regularMarketChangePercent"])):
                continue
            jour = datetime.fromtimestamp(q["regularMarketTime"], timezone.utc).strftime("%Y-%m-%d")
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError, OSError):
            continue
        retenus.append((q, nom, jour))
    retenus.sort(key=lambda x: -abs(x[0]["regularMarketChangePercent"]))
    return [{
        "quoi": (f"{nom} ({q['symbol']}) : {_nombre(q['regularMarketChangePercent'], 1, True)} % "
                 f"sur la séance du {jour}, parmi les actions américaines les plus échangées."),
        "url": _url(q["symbol"]),
        "date": jour,
    } for q, nom, jour in retenus[:5]]


def reperes():
    """Rend (éléments, erreurs). Une panne du téléchargement ou du screener n'empêche pas l'autre."""
    import yfinance as yf

    elements, erreurs = [], []
    cours = None
    try:
        def lire(symboles):
            return yf.download(symboles, period="15d", interval="1d",
                               auto_adjust=True, progress=False, threads=True, timeout=4)["Close"]

        cours = lire([s for s, _, _ in REPERES])
        vides = [s for s, _, _ in REPERES if s not in cours or cours[s].dropna().empty]
        if vides:  # Yahoo oublie souvent un symbole au hasard : une seule deuxième chance
            try:
                relus = lire(vides)
            except Exception:  # les absents sont signalés plus bas
                relus = {}
            cours = {s: relus[s] if s in vides and s in relus else cours.get(s) for s, _, _ in REPERES}
    except Exception as e:
        erreurs.append(f"Cours de marché : {type(e).__name__}")
    if cours is not None:
        trouves, absents = [], []
        for symbole, nom, unite in REPERES:
            serie = cours.get(symbole)
            texte = phrase(nom, unite, serie) if serie is not None else None
            if not texte:
                absents.append(nom)
            else:
                if symbole.endswith("=F"):
                    texte += " Contrat à terme : l'écart peut venir du passage au contrat suivant."
                trouves.append({"quoi": texte, "url": _url(symbole),
                                "date": re.search(r" le (\d{4}-\d\d-\d\d),", texte)[1]})
        if absents:
            erreurs.append("Cours de marché absents : " + ", ".join(absents))
        elements += trouves
    try:
        actions = mouvements(yf.screen("most_actives", count=25)["quotes"])
        elements += actions
        if not actions:
            erreurs.append("Actions les plus échangées : aucune exploitable")
    except Exception as e:
        erreurs.append(f"Actions les plus échangées : {type(e).__name__}")
    return elements, erreurs
