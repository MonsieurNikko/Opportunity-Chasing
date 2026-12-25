"""Cours de marché récents pour Radar : repères mondiaux et actions les plus échangées, sans IA.

Yahoo Finance via yfinance, importé dans reperes() pour ne pas ralentir le démarrage.
Ne rend que des textes et des liens, et n'écrit aucun fichier."""

import math
import re
import threading
import unicodedata
from datetime import datetime, timezone
from urllib.parse import quote

from backend.outils.veille import borner_texte

DELAI_COMPLETION = 10  # secondes pour toutes les lectures de completer ; une lecture bloquée n'attend pas
SOCIETES = {"inc", "incorporated", "corp", "corporation", "company", "group", "groupe", "holding", "holdings", "plc",
            "the", "ltd", "limited", "class", "banco", "sa", "se", "ag", "nv", "co", "and", "of", "s", "a", "n", "v"}
TYPES_ACTIONS = {"EQUITY", "CRYPTOCURRENCY"}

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


def _sans_accents(texte):
    return unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode().casefold()


def _concorde(entreprise, nom):
    """Vrai si un nom contient tous les mots de l'autre, s'écrit pareil sans espaces, ou est son sigle."""
    mots_a, mots_b = ([m for m in re.findall(r"[a-z0-9]+", _sans_accents(x).replace("'", "")) if m not in SOCIETES]
                      for x in (entreprise, nom))
    if not mots_a or not mots_b:
        return False
    if set(mots_a) <= set(mots_b) or set(mots_b) <= set(mots_a):
        return True
    a, b = "".join(mots_a), "".join(mots_b)
    if min(len(a), len(b)) >= 4 and (a.startswith(b) or b.startswith(a)):
        return True
    sigle = "".join(m[0] for m in re.findall(r"[a-z0-9]+", _sans_accents(nom)))
    return len(a) >= 3 and sigle.startswith(a)


def _jour(ts):
    if ts is None or ts <= 0:
        return None
    try:
        return datetime.fromtimestamp(ts, timezone.utc).date()
    except (OverflowError, OSError, ValueError):
        return None


def _chiffres(symbole, info, aujourdhui):
    def valeur(*cles):
        return next((info[c] for c in cles if _fini(info.get(c))), None)

    chiffres = {}
    prix = valeur("currentPrice", "regularMarketPrice")
    if prix is not None and prix > 0:
        chiffres["prix"] = round(prix, 2)
    if isinstance(info.get("currency"), str) and info["currency"]:
        chiffres["devise"] = info["currency"]
        if info["currency"] == "GBp":  # Londres cote en pence
            chiffres["devise"] = "GBP"
            if "prix" in chiffres:
                chiffres["prix"] = round(prix / 100, 2)
    objectif = valeur("targetMedianPrice")
    avis = valeur("numberOfAnalystOpinions")
    if objectif is not None and objectif > 0 and avis is not None and avis >= 3 and avis.is_integer() and "prix" in chiffres:
        if info.get("currency") == "GBp":
            objectif /= 100
        chiffres.update(objectif_analystes=round(objectif, 2), nb_analystes=int(avis),
                        ecart_objectif_pct=round((objectif / chiffres["prix"] - 1) * 100, 1))
    pe = valeur("forwardPE")
    if pe is not None and pe > 0:
        chiffres["multiple_benefices"] = round(pe, 2)
    an = valeur("52WeekChange")
    if an is not None:
        chiffres["variation_1an_pct"] = round(an * 100, 2)
    jour = _jour(valeur("earningsTimestampStart", "earningsTimestamp"))
    if jour and jour >= aujourdhui:
        chiffres["resultats"] = jour.isoformat()
        chiffres["resultats_estimes"] = bool(info.get("isEarningsDateEstimate", True))
    chiffres.update(source=_url(symbole), date=aujourdhui.isoformat())
    return chiffres


def completer(pistes):
    """Rend (pistes, retirees) : retire les symboles d'une autre entreprise et ajoute des chiffres de Yahoo."""
    try:
        import yfinance as yf
    except ImportError:
        return pistes, []

    lues = [None] * len(pistes)

    def lire():
        # L'une après l'autre : en parallèle, Yahoo refuse parfois une connexion et le fil reste bloqué dessus.
        for i, piste in enumerate(pistes):
            try:
                lues[i] = dict(yf.Ticker(piste["ticker"]).info)
            except Exception:  # panne : la piste reste, sans chiffres
                pass

    fil = threading.Thread(target=lire, daemon=True)
    fil.start()
    fil.join(DELAI_COMPLETION)
    gardees, retirees = [], []
    aujourdhui = datetime.now(timezone.utc).date()
    for piste, info in zip(pistes, list(lues)):
        noms = [n for n in ((info or {}).get("longName"), (info or {}).get("shortName")) if isinstance(n, str) and n]
        if not noms:
            gardees.append(piste)
        elif info.get("quoteType") not in TYPES_ACTIONS or not any(_concorde(piste["entreprise"], n) for n in noms):
            retirees.append(piste["entreprise"])
        else:
            gardees.append({**piste, "chiffres": _chiffres(piste["ticker"], info, aujourdhui)})
    return gardees, retirees
