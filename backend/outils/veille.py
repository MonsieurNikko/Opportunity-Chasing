"""Veille publique : flux RSS de news, essais cliniques Phase 3, contrats fédéraux US, recherche et santé financière.

Appelé en sous-processus par backend.reunion (`python -m backend.outils.veille`), par moniteur et pour valider un ticker.
Ne juge pas l'opportunité et n'écrit aucun fichier."""
import argparse
import functools
import json
import queue
import re
import sys
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zlib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from backend.chemins import CATALOGUE

UA = {"User-Agent": "Mozilla/5.0 (rich-veille)"}
MAX_ARTICLES, MAX_ARTICLES_TICKER, MAX_PAR_THEME = 100, 60, 15
MAX_FLUX, DUREE_MAX = 2_000_000, 90


def google(requete, *, jours=2, langue="en"):
    locale = ("fr", "FR", "FR:fr") if langue == "fr" else ("en-US", "US", "US:en")
    q = urllib.parse.urlencode({"q": f"{requete} when:{jours}d", "hl": locale[0], "gl": locale[1], "ceid": locale[2]})
    return f"https://news.google.com/rss/search?{q}"


CATEGORIES = {  # thème -> catégories « variante/catégorie » du catalogue
    "geopolitique": ["full/politics", "full/crisis", "full/middleeast"],
    "ia_tech": ["tech/ai", "tech/hardware", "full/ai"],
    "science_sante": ["full/science"],
    "energie": ["energy/energy"],
    "matieres": ["commodity/critical-minerals", "commodity/supply-chain"],
    "crypto": ["finance/crypto"],
    "marches": ["finance/markets", "finance/centralbanks", "finance/ipo"],
    "defense": [],
}
EN_PLUS = [  # (theme, source, url), toujours lus
    ("science_sante", "Google News FDA", google("FDA approval")),
    ("science_sante", "Google News biotech", google("biotech clinical trial results")),
    ("defense", "Breaking Defense", "https://breakingdefense.com/feed/"),
    ("defense", "Google News défense", google("defense contract military")),
]
SECOURS = [  # sans catalogue
    ("geopolitique", "BBC", "https://feeds.bbci.co.uk/news/world/rss.xml"),
    ("ia_tech", "Google News IA", google("semiconductor AI chips")),
    ("energie", "OilPrice", "https://oilprice.com/rss/main"),
    ("crypto", "Cointelegraph", "https://cointelegraph.com/rss"),
    ("marches", "CNBC", "https://www.cnbc.com/id/100003114/device/rss/rss.html"),
]


def flux_du_catalogue(chemin, categories_par_theme=CATEGORIES):
    """[(theme, source, url)] ; lève une exception si le catalogue est absent ou illisible."""
    texte = chemin.read_text(encoding="utf-8")
    variantes = json.JSONDecoder().raw_decode(texte, texte.index("= ") + 2)[0]["variantFeeds"]
    flux = []
    for theme, categories in categories_par_theme.items():
        for categorie in categories:
            variante, nom = categorie.split("/")
            flux += [(theme, f["name"], f["url"]) for f in variantes.get(variante, {}).get(nom, [])
                     if str(f.get("url", "")).startswith(("https://", "http://"))]  # jamais file:
    if not flux:
        raise ValueError("aucun flux dans les catégories attendues")
    return flux


def lire(url, donnees=None, timeout=20, maxi=5_000_000):
    """timeout borne aussi la lecture entière : un serveur au compte-gouttes ne la prolonge pas."""
    entetes = {**UA, "Content-Type": "application/json"} if donnees else UA
    fin, blocs, taille = time.monotonic() + timeout, [], 0
    with urllib.request.urlopen(urllib.request.Request(url, donnees, entetes), timeout=timeout) as r:
        while taille <= maxi and (bloc := r.read1(65536)):
            blocs.append(bloc)
            taille += len(bloc)
            if time.monotonic() > fin:
                raise TimeoutError(f"lecture de plus de {timeout:.0f} s")
        if taille <= maxi and getattr(r, "length", None):  # read1 ne signale pas une réponse coupée
            raise OSError("réponse incomplète")
    contenu = b"".join(blocs)
    if contenu[:2] == b"\x1f\x8b":  # gzip non demandé par certains serveurs
        contenu = zlib.decompressobj(31).decompress(contenu, maxi + 1)
    if len(contenu) > maxi:
        raise ValueError(f"réponse de plus de {maxi} octets")
    return contenu


def lire_date(texte):
    try:
        return parsedate_to_datetime(texte)
    except (TypeError, ValueError):
        return datetime.fromisoformat((texte or "").strip().replace("Z", "+00:00"))


ATOM, RSS1, DC = "http://www.w3.org/2005/Atom", "http://purl.org/rss/1.0/", "http://purl.org/dc/elements/1.1/"


def decouper(tag):
    """'{espace}nom' -> (espace, nom)."""
    espace, _, nom = tag.rpartition("}")
    return espace.lstrip("{"), nom


def parse_rss(xml, theme, source, *, avec_extraits=False):
    """RSS 2.0, RDF et Atom. Les balises d'extensions (media:title, media:source...) sont ignorées."""
    articles = []
    for item in ET.fromstring(xml).iter():
        espace, nom = decouper(item.tag)
        if espace not in ("", RSS1, ATOM) or nom not in ("item", "entry"):
            continue
        champs, url = {}, ""
        # les balises RSS passent avant les balises Atom glissées dans le même article
        for enfant in sorted(item, key=lambda x: decouper(x.tag)[0] == ATOM):
            espace, nom = decouper(enfant.tag)
            if avec_extraits and (espace, nom) == ("http://purl.org/rss/1.0/modules/content/", "encoded"):
                champs.setdefault("contenu", (enfant.text or "").strip())
            if not (espace in ("", RSS1, ATOM) or (espace, nom) == (DC, "date")) or (nom == "source" and espace):
                continue
            champs.setdefault(nom, (enfant.text or "").strip())
            if nom == "link" and enfant.get("rel", "alternate") == "alternate":
                url = url or (enfant.get("href") or enfant.text or "").strip()
        titre, origine = champs.get("title", ""), champs.get("source", "")
        if origine.startswith(("http://", "https://", "//")):
            origine = ""
        if origine:
            titre = titre.removesuffix(f" - {origine}")
        try:
            date = lire_date(champs.get("pubDate") or champs.get("published") or champs.get("date")
                             or champs.get("updated"))
        except ValueError:
            continue  # sans date fiable, impossible de garantir « moins de 3 jours »
        article = {"titre": titre, "source": origine or source, "url": url, "date": date, "theme": theme}
        if avec_extraits:
            from backend.outils.documents import texte_html

            contenu = champs.get("contenu") or champs.get("content") or champs.get("description") or champs.get("summary")
            if contenu:
                article["extrait"] = texte_html(contenu[:20000])
        articles.append(article)
    return articles


def lire_rss(theme, source, url, timeout):
    articles = parse_rss(lire(url, timeout=timeout, maxi=MAX_FLUX), theme, source)
    if not articles:
        raise ValueError("aucun article daté")
    return articles


def telecharger(flux, duree=DUREE_MAX, lecteur=lire_rss):
    """(articles, erreurs, nb_ok). 16 fils, 2 au plus par domaine, durée totale bornée."""
    voies = {}
    for i, f in enumerate(flux):
        voies.setdefault((urllib.parse.urlsplit(f[2]).netloc, i % 2), []).append(f)
    file, resultats, fin = queue.Queue(), {}, time.monotonic() + duree
    for voie in sorted(voies.values(), key=len, reverse=True):
        file.put(voie)

    def travailler():
        while not file.empty():
            try:
                voie = file.get_nowait()
            except queue.Empty:
                return
            for f in voie:
                reste = fin - time.monotonic()
                if reste <= 0:
                    return
                try:
                    resultats[f] = lecteur(*f, min(10, reste))
                except Exception as e:
                    resultats[f] = e

    # fils « daemon » : un serveur qui traîne ne retarde pas la sortie au-delà de la durée
    fils = [threading.Thread(target=travailler, daemon=True) for _ in range(min(16, len(flux)))]
    for t in fils:
        t.start()
    for t in fils:
        t.join(max(0, fin - time.monotonic()))
    articles, erreurs, nb_ok = [], [], 0
    for f in flux:
        r = resultats.get(f, TimeoutError(f"non lu : durée totale de {duree} s dépassée"))
        if isinstance(r, Exception):
            erreurs.append(f"{f[1]} ({f[0]}) : {r}")
        else:
            articles += r
            nb_ok += 1
    return articles, erreurs, nb_ok


def yahoo_news(ticker):
    import yfinance as yf

    articles = []
    for x in yf.Ticker(ticker).news:
        c = x.get("content") or {}
        if not c.get("pubDate"):
            continue
        lien = c.get("canonicalUrl") or c.get("clickThroughUrl") or {}
        articles.append({"titre": (c.get("title") or "").strip(),
                         "source": (c.get("provider") or {}).get("displayName") or "Yahoo Finance",
                         "url": lien.get("url") or "",
                         "date": datetime.fromisoformat(c["pubDate"].replace("Z", "+00:00")), "theme": ticker})
    return articles


def trier(articles, maintenant, par_theme=None, maxi=MAX_ARTICLES):
    """Moins de 3 jours, sans doublon, plus récents d'abord ; les thèmes se partagent le maximum à tour de rôle."""
    vus, gardes, compte = set(), [], {}
    dates = [(a["date"] if a["date"].tzinfo else a["date"].replace(tzinfo=timezone.utc), a) for a in articles]
    for date, a in sorted(dates, key=lambda d: d[0], reverse=True):
        cle = re.sub(r"\W+", " ", a["titre"].lower()).strip()
        age = maintenant - date
        if not cle or cle in vus or age > timedelta(days=3) or age < -timedelta(hours=1):
            continue
        rang = compte.get(a["theme"], 0)
        if par_theme and rang >= par_theme:
            continue
        vus.add(cle)
        compte[a["theme"]] = rang + 1
        gardes.append((rang if par_theme else 0, date, a))
    gardes = sorted(sorted(gardes, key=lambda g: g[0])[:maxi], key=lambda g: g[1], reverse=True)
    return [{**a, "date": d.astimezone(timezone.utc).isoformat(timespec="seconds")} for _, d, a in gardes]


def verifier_ticker(ticker):
    ticker = ticker.upper()
    if not re.fullmatch(r"[A-Z0-9^][A-Z0-9.\-^=]{0,19}", ticker):
        raise ValueError(f"ticker invalide : {ticker!r}")
    return ticker


def nom_entreprise(ticker):
    """longname Yahoo sans les formes juridiques finales, casse et apostrophes gardées ; "" si introuvable."""
    import yfinance as yf

    mots = (yf.Ticker(ticker).info.get("longName") or "").replace('"', " ").split()
    while mots and not normaliser(mots[-1]):
        mots.pop()
    return " ".join(mots).rstrip(",")


SOURCES_MONDE = [
    ("cyber", "The Record", "https://therecord.media/feed"),
    ("cyber", "DataBreaches", "https://databreaches.net/feed/"),
    ("seismes", "USGS", "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_week.geojson"),
    ("catastrophes", "GDACS", "https://www.gdacs.org/gdacsapi/api/events/geteventlist/MAP?eventtype=EQ,FL,WF,DR,TC,VO"),
    ("ports", "IMF PortWatch", "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/"
     "portwatch_disruptions_database/FeatureServer/0/query?where=1%3D1&outFields=*&orderByFields=fromdate%20DESC"
     "&resultRecordCount=20&returnGeometry=false&f=json"),
    ("navires", "UKMTO", "https://hormuz.data-tracking.net/api/incidents"),
]
CONFLIT = re.compile(r"\b(wars?|warfare|airstrikes?|strikes?|missiles?|invasions?|invades?|bombings?|bombardments?|"
                     r"shelling|offensives?|ceasefire|guerres?|frappes?|bombardements?|cessez-le-feu|"
                     r"(drone|military|armed|rocket) attacks?|attaques? (armées?|de drones?))\b", re.I)
GRAVITES = {"red": 3, "orange": 2, "green": 1}


def lien_web(url):
    if not isinstance(url, str) or not url or len(url) > 2000 or re.search(r"[\s<>\"'\x00-\x1f\x7f]", url):
        return False
    try:
        u = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    return u.scheme in ("http", "https") and bool(u.hostname) and not u.username and not u.password


def borner_texte(x):
    return " ".join(x.split())[:300] if isinstance(x, str) else ""


def lire_monde(theme, source, url, timeout):
    if theme in ("conflits", "cyber"):
        return [a for a in lire_rss(theme, source, url, timeout)
                if lien_web(a["url"]) and (theme == "cyber" or CONFLIT.search(a["titre"]))]

    donnees = json.loads(lire(url, timeout=timeout, maxi=10_000_000 if theme == "catastrophes" else 5_000_000))
    maintenant = datetime.now(timezone.utc)
    evenements = []

    def ajouter(titre, date, lien, lieu=None, gravite=None):
        titre = borner_texte(titre)
        if not titre or not lien_web(lien):
            return
        if not date.tzinfo:
            date = date.replace(tzinfo=timezone.utc)
        age = maintenant - date
        if age < -timedelta(hours=1) or theme in ("seismes", "navires") and age >= timedelta(days=7):
            return
        e = {"theme": theme, "titre": titre, "date": date.astimezone(timezone.utc).isoformat(timespec="seconds"),
             "url": lien, "source": borner_texte(source)}
        lieu = borner_texte(lieu)
        if lieu:
            e["lieu"] = lieu
        if nombre(gravite) is not None or (texte(gravite) and gravite.lower() in GRAVITES):
            e["gravite"] = gravite
        evenements.append(e)

    if theme == "navires":
        table, chaines = donnees["t"], donnees["s"]
        colonnes, indices = table["c"], table["k"]
        for ligne in table["r"]:
            try:
                # Seules les colonnes de « k » contiennent des indices. L'horodatage est en secondes.
                incident = dict(zip(colonnes, ligne))
                for i in indices:
                    v = ligne[i]
                    if v is not None:
                        if type(v) is not int or v < 0:
                            raise ValueError("indice invalide")
                        incident[colonnes[i]] = chaines[v]
                ts = nombre(incident["ts"])
                if ts is None:
                    raise ValueError("horodatage invalide")
                ajouter(incident["text"], datetime.fromtimestamp(ts, timezone.utc),
                        "https://www.ukmto.org/", incident.get("place"))
            except (KeyError, IndexError, TypeError, ValueError, OSError, OverflowError):
                continue
        return evenements

    limite_ports = (maintenant - timedelta(days=30)).timestamp() * 1000
    for element in donnees["features"]:
        try:
            p = element["attributes" if theme == "ports" else "properties"]
            if theme == "ports":
                fin = p.get("todate")
                fin_n = nombre(fin)
                if fin is None or (fin_n is not None and fin_n > limite_ports):
                    debut = nombre(p.get("fromdate"))
                    if debut is None:
                        continue
                    ajouter(p.get("htmlname") or p.get("eventname"),
                            datetime.fromtimestamp(debut / 1000, timezone.utc),
                            "https://portwatch.imf.org/", p.get("country"), p.get("alertlevel"))
            elif theme == "seismes":
                magnitude = nombre(p.get("mag"))
                if (magnitude or 0) >= 6 or p.get("alert") in ("orange", "red"):
                    horodatage = nombre(p.get("time"))
                    if horodatage is None:
                        continue
                    ajouter(p.get("title"), datetime.fromtimestamp(horodatage / 1000, timezone.utc),
                            p.get("url"), p.get("place"), magnitude)
            elif str(p.get("alertlevel") or "").lower() in ("orange", "red") and str(p.get("iscurrent")).lower() == "true":
                ajouter(p.get("name"), lire_date(p.get("fromdate")), p["url"]["report"],
                        p.get("country"), p.get("alertlevel"))
        except (KeyError, IndexError, TypeError, ValueError, OSError, OverflowError, AttributeError):
            continue
    return evenements


def priorite(e):
    niveau = e.get("gravite", 0)
    return (GRAVITES[niveau.lower()] if isinstance(niveau, str) else niveau), e["date"]


def monde():
    try:
        conflits = flux_du_catalogue(CATALOGUE, {"conflits": ["full/crisis", "full/middleeast"]})
    except Exception:
        conflits = [("conflits", *SECOURS[0][1:])]
    conflits = list({f[2]: f for f in reversed(conflits)}.values())[::-1][:10]
    liste, erreurs, _ = telecharger(SOURCES_MONDE + conflits, 15, lire_monde)
    par_theme = {}
    for e in liste:
        par_theme.setdefault(e["theme"], []).append(e)
    for theme, evenements in par_theme.items():
        if theme in ("conflits", "cyber"):
            evenements = trier(evenements, datetime.now(timezone.utc), maxi=6)
        else:
            evenements.sort(key=priorite, reverse=True)
            vus, uniques = set(), []
            for e in evenements:
                cle = (re.sub(r"\W+", " ", e["titre"].lower()).strip(), e["url"])
                if cle not in vus:
                    vus.add(cle)
                    uniques.append(e)
            evenements = uniques[:6]
        par_theme[theme] = evenements[:6]
        for e in par_theme[theme]:
            e.pop("theme", None)
            e["titre"], e["source"] = borner_texte(e["titre"]), borner_texte(e["source"])
    return par_theme, erreurs


def news(ticker=None):
    if ticker:
        ticker = verifier_ticker(ticker)
    ex = ThreadPoolExecutor(1)
    # Sans ticker, `actualites` lit aussi les flux de conflits : l'un après l'autre, pour rester à 2 requêtes par domaine.
    tache = ex.submit(monde) if ticker else None
    try:
        sortie = actualites(ticker)
    except Exception:
        ex.shutdown(wait=False, cancel_futures=True)
        raise
    try:
        sortie["monde"], erreurs = (tache or ex.submit(monde)).result(timeout=16)
        sortie["sources_en_erreur"] += [e[:300] for e in erreurs]
    except Exception as e:
        sortie["monde"] = {}
        sortie["sources_en_erreur"].append(f"monde : {e}"[:300])
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    return sortie


def actualites(ticker):
    erreurs, couverture = [], None
    if ticker:
        crypto = re.fullmatch(r"(\w+)-(USD|EUR)", ticker)
        if crypto:
            requete = f"{crypto[1]} crypto"
        else:
            try:  # « AI stock » pour AI.PA (Air Liquide) ne ramenait que du bruit
                nom = nom_entreprise(ticker)
                if not nom:
                    raise ValueError("pas de longname")
                requete = f'"{nom}" stock'
            except Exception as e:
                requete = f"{ticker.split('.')[0]} stock"
                erreurs.append(f"nom d'entreprise introuvable, recherche « {requete} » : {e}")
        articles, reussies = [], 0
        for nom, f in (("Google News", lambda: parse_rss(lire(google(requete)), ticker, "Google News")),
                       ("yfinance news", lambda: yahoo_news(ticker))):
            try:
                trouves = f()
                if not trouves:
                    raise ValueError("aucun article reçu")
                articles += trouves
                reussies += 1
            except Exception as e:
                erreurs.append(f"{nom} : {e}")
    else:
        try:
            flux = flux_du_catalogue(CATALOGUE) + EN_PLUS
        except Exception as e:
            erreurs.append(f"catalogue World Monitor indisponible, courte liste utilisée : {e}")
            flux = SECOURS + EN_PLUS
        flux = list({f[2]: f for f in reversed(flux)}.values())[::-1]  # une URL, une lecture
        articles, en_panne, reussies = telecharger(flux)
        erreurs += en_panne
        couverture = {"flux_demandes": len(flux), "flux_ok": reussies}
    if not reussies:
        raise RuntimeError("toutes les sources ont échoué : " + " ; ".join(erreurs[:10]))
    maintenant = datetime.now(timezone.utc)
    sortie = {"ok": True, "date": maintenant.isoformat(timespec="seconds"),
              "articles": trier(articles, maintenant, maxi=MAX_ARTICLES_TICKER) if ticker
              else trier(articles, maintenant, MAX_PAR_THEME),
              "sources_en_erreur": erreurs}
    if couverture:
        sortie["couverture"] = couverture
    return sortie


def normaliser(nom):
    # « KGaA » reste : Merck KGaA n'est pas Merck & Co.
    mots = re.sub(r"[^\w]+", " ", (nom or "").lower().replace(".", "")).split()
    formes = {"inc", "incorporated", "plc", "ltd", "limited", "corp", "corporation", "co", "company",
              "sa", "ag", "nv", "se", "as", "ab", "the", "and", "publ", "aktiengesellschaft"}
    # formes juridiques retirées à la fin seulement : « AB Science », « Co-Diagnostics » gardent leur début
    while mots and mots[-1] in formes:
        mots.pop()
    return " ".join(mots[1:] if mots[:1] == ["the"] else mots)


def choisir_ticker(nom, resultats, secteur="Healthcare", places=None):
    """Premier résultat action dont le nom est identique (formes juridiques ignorées), sinon None."""
    cible = normaliser(nom)
    for q in resultats:
        # secteur santé exigé pour les essais : « EMS » (labo brésilien) tombait sur EMS Limited, sans rapport
        # shortname seulement sans longname : MRK.DE (Merck KGaA) a pour shortname « MERCK »
        if (cible and q.get("quoteType") == "EQUITY" and (not secteur or q.get("sector") == secteur)
                and (not places or q.get("exchange") in places)
                and cible == normaliser(q.get("longname") or q.get("shortname"))):
            return q.get("symbol")
    return None


@functools.cache  # --boucle : pas des centaines de recherches à chaque tour (les échecs ne sont pas mis en cache)
def recherche_yahoo(nom):
    import yfinance as yf

    return yf.Search(nom, max_results=6, news_count=0, timeout=10).quotes


def chercher_tickers(noms, choisir, duree=DUREE_MAX):
    # une à une (~40 s) : en parallèle, Yahoo refuse les connexions après quelques dizaines
    tickers, echecs, sautes, fin = {}, [], [], time.monotonic() + duree
    for nom in sorted(noms):
        if time.monotonic() >= fin:
            sautes.append(nom)
            continue
        try:
            tickers[nom] = choisir(recherche_yahoo(nom), nom)
        except Exception as e:
            echecs.append(e)
    erreurs = [f"yfinance search : {len(echecs)} noms non cherchés ({echecs[0]})"] if echecs else []
    if sautes:
        erreurs.append(f"yfinance search : durée de {duree} s dépassée, {len(sautes)} noms non cherchés : "
                       + " ; ".join(sautes[:20]) + (" ; …" if len(sautes) > 20 else ""))
    return tickers, erreurs


def essais(jours=120):
    debut = datetime.now(timezone.utc).date()
    params = {"filter.advanced": "AREA[Phase]PHASE3 AND AREA[LeadSponsorClass]INDUSTRY AND "
                                 f"AREA[PrimaryCompletionDate]RANGE[{debut},{debut + timedelta(days=jours)}]",
              "sort": "PrimaryCompletionDate:asc", "pageSize": 1000,
              "fields": "NCTId,BriefTitle,LeadSponsorName,Phase,PrimaryCompletionDate"}
    etudes = []
    while True:
        page = json.loads(lire("https://clinicaltrials.gov/api/v2/studies?" + urllib.parse.urlencode(params)))
        etudes += page["studies"]
        if not page.get("nextPageToken"):
            break
        params["pageToken"] = page["nextPageToken"]
    liste = []
    for e in etudes:
        p = e["protocolSection"]
        nct = p["identificationModule"]["nctId"]
        liste.append({"nct_id": nct, "titre": p["identificationModule"].get("briefTitle"),
                      "sponsor": p["sponsorCollaboratorsModule"]["leadSponsor"]["name"],
                      "phase": "/".join(p.get("designModule", {}).get("phases", [])) or None,
                      "fin_prevue": p["statusModule"].get("primaryCompletionDateStruct", {}).get("date"),
                      "url": f"https://clinicaltrials.gov/study/{nct}", "ticker": None})
    tickers, erreurs = chercher_tickers({x["sponsor"] for x in liste}, lambda q, n: choisir_ticker(n, q))
    for x in liste:
        x["ticker"] = tickers.get(x["sponsor"])
    return {"ok": True, "essais": liste, "sources_en_erreur": erreurs}


PLACES_US = {"NYQ", "NMS", "NGM", "NCM", "ASE"}


def ticker_contrat(nom, resultats):
    # sans filtre de secteur, un nom d'un seul mot est ambigu : « Crane & Co. » (papier monnaie, Crane NXT) != CR
    return choisir_ticker(nom, resultats, None, PLACES_US) if len(normaliser(nom).split()) > 1 else None


def contrats(jours=14, avec_tickers=True):
    fin = datetime.now(timezone.utc).date()
    debut = str(fin - timedelta(days=jours))
    corps = {"filters": {"award_type_codes": ["A", "B", "C", "D"], "time_period": [
        # new_awards_only : date du contrat initial, pas la dernière activité d'un vieux contrat
        {"start_date": debut, "end_date": str(fin), "date_type": "new_awards_only"}]},
        "fields": ["Recipient Name", "Award Amount", "Awarding Agency", "Base Obligation Date", "Description",
                   "generated_internal_id"],
        "sort": "Award Amount", "order": "desc", "limit": 100, "page": 1}
    page = json.loads(lire("https://api.usaspending.gov/api/v2/search/spending_by_award/",
                           json.dumps(corps).encode()))
    lignes = page["results"]
    liste = [{"entreprise": x["Recipient Name"], "montant_usd": x["Award Amount"], "agence": x["Awarding Agency"],
              "date": x["Base Obligation Date"], "description": x["Description"],
              "url": "https://www.usaspending.gov/award/" + urllib.parse.quote(x["generated_internal_id"]),
              "ticker": None}
             for x in lignes if (x["Base Obligation Date"] or "") >= debut]
    tickers, erreurs = chercher_tickers({c["entreprise"] for c in liste if c["entreprise"]},
                                        lambda q, n: ticker_contrat(n, q)) if avec_tickers else ({}, [])
    for c in liste:
        c["ticker"] = tickers.get(c["entreprise"])
    # une seule page, triée par montant : « autres_non_lus » signale que les plus petits manquent
    return {"ok": True, "contrats": liste, "sources_en_erreur": erreurs,
            "couverture": {"recus": len(liste), "autres_non_lus": page["page_metadata"]["hasNext"],
                           "par_agence": dict(Counter(c["agence"] for c in liste).most_common())}}


def arxiv(requete, depuis):
    q = f'all:"{requete}"' if requete else "cat:cs.AI OR cat:q-bio.BM OR cat:quant-ph"
    xml = lire("https://export.arxiv.org/api/query?" + urllib.parse.urlencode(
        {"search_query": q, "sortBy": "submittedDate", "sortOrder": "descending", "max_results": 20}))
    return [{"titre": " ".join(a["titre"].split()), "source": "arXiv", "url": a["url"],
             "date": a["date"].isoformat(timespec="seconds"), "score": None}
            for a in parse_rss(xml, "", "arXiv") if a["date"] >= depuis]


def hacker_news(requete, depuis):
    params = {"tags": "story", "hitsPerPage": 20,
              "numericFilters": f"created_at_i>{int(depuis.timestamp())},points>{10 if requete else 100}"}
    if requete:
        params["query"] = requete
    hits = json.loads(lire("https://hn.algolia.com/api/v1/search_by_date?" + urllib.parse.urlencode(params)))["hits"]
    return [{"titre": h["title"], "source": "Hacker News",
             "url": h.get("url") or f"https://news.ycombinator.com/item?id={h['objectID']}",
             "date": h["created_at"], "score": h["points"]} for h in hits]


def recherche(requete=None):
    requete = (requete or "").replace('"', " ").strip()
    maintenant = datetime.now(timezone.utc)
    resultats, erreurs, reussies = [], [], 0
    for nom, f, jours in (("arXiv", arxiv, 30), ("Hacker News", hacker_news, 30 if requete else 7)):
        try:
            resultats += f(requete, maintenant - timedelta(days=jours))
            reussies += 1
        except Exception as e:
            erreurs.append(f"{nom} : {e}")
    if not reussies:
        raise RuntimeError("toutes les sources ont échoué : " + " ; ".join(erreurs))
    return {"ok": True, "resultats": sorted(resultats, key=lambda r: r["date"], reverse=True),
            "sources_en_erreur": erreurs}


def classer(texte):
    """Nature d'une transaction de dirigeant d'après le texte Yahoo. Seul « achat_marche » est un achat payé."""
    for debut, nature in (("purchase", "achat_marche"), ("sale", "vente"), ("stock award", "attribution"),
                          ("conversion", "exercice"), ("stock gift", "don")):
        if str(texte).lower().startswith(debut):
            return nature
    return "inconnu"


def nombre(x):
    """float fini ou None (pas de NaN ni bool dans le JSON)."""
    return float(x) if type(x) in (int, float) and abs(x) < float("inf") else None


def flux_libre(t):
    """(montant sur 12 mois, période). info['freeCashflow'] de Yahoo est écarté : positif pour NVAX
    alors que ses 4 derniers trimestres consomment plus de 200 M$."""
    for attribut, n, periode in (("quarterly_cashflow", 4, "4 derniers trimestres"),
                                 ("cashflow", 1, "dernier exercice annuel")):
        table = getattr(t, attribut)  # l'annuel n'est demandé à Yahoo que si besoin
        if "Free Cash Flow" in table.index:
            v = table.loc["Free Cash Flow"].dropna().sort_index(ascending=False).iloc[:n]
            # 4 trimestres = ~273 jours ; des semestres (Europe) ou un trou couvriraient plus d'un an
            if len(v) == n and (n == 1 or 250 <= (v.index[0] - v.index[-1]).days <= 300):
                return float(v.sum()), f"{periode} clos le {v.index[0].date()}"
    return None, None


def texte(x):
    """Cellule pandas vide = NaN (qui est « vrai » en Python et interdit en JSON)."""
    return x if isinstance(x, str) and x else None


def transactions(t):
    table = t.insider_transactions
    if table is None or table.empty:
        return []
    limite = datetime.now() - timedelta(days=365)
    table = table[table["Start Date"] >= limite].sort_values("Start Date", ascending=False)
    return [{"date": x["Start Date"].date().isoformat(), "nom": texte(x["Insider"]), "poste": texte(x["Position"]),
             "type": classer(x["Text"]), "actions": nombre(x["Shares"]), "montant": nombre(x["Value"]),
             "texte": texte(x["Text"])} for x in table.to_dict("records")]


def documents(t):
    liste = sorted(t.sec_filings or [], key=lambda d: str(d.get("date")), reverse=True)[:10]
    return [{"type": d.get("type"), "date": str(d.get("date")), "titre": d.get("title"), "url": d.get("edgarUrl")}
            for d in liste]


def compter_achats(liste):
    """Sur 12 mois. Aucun achat identifié mais des lignes sans texte : on ne sait pas (null), pas « zéro »."""
    if not liste:  # liste vide : Yahoo ne couvre pas (fréquent en Europe), pas « zéro achat »
        return {"achats_sur_le_marche": None, "transactions_inconnues": None}
    achats = sum(x["type"] == "achat_marche" for x in liste)
    inconnues = sum(x["type"] == "inconnu" for x in liste)
    return {"achats_sur_le_marche": None if inconnues and not achats else achats,
            "transactions_inconnues": inconnues}


def sante(ticker):
    import yfinance as yf

    ticker = verifier_ticker(ticker)
    t = yf.Ticker(ticker)
    info = t.info
    if info.get("quoteType") != "EQUITY":
        raise ValueError(f"{ticker} : pas de données d'entreprise (action attendue)")
    erreurs = []

    def essayer(nom, f, defaut):
        try:
            return f()
        except Exception as e:
            erreurs.append(f"{nom} : {e}")
            return defaut

    flux, periode = essayer("flux de trésorerie", lambda: flux_libre(t), (None, None))
    tresorerie = nombre(info.get("totalCash"))
    mois = None
    if tresorerie is not None and flux is not None and flux < 0:
        mois = round(tresorerie / -flux * 12, 1)
    decouvert = nombre(info.get("shortPercentOfFloat"))
    liste = essayer("transactions des dirigeants", lambda: transactions(t), None)
    return {"ok": True, "ticker": ticker, "devise": info.get("financialCurrency"), "tresorerie": tresorerie,
            "flux_libre_annuel": flux, "flux_periode": periode, "mois_de_tresorerie": mois,
            "dette": nombre(info.get("totalDebt")),
            "actions_en_circulation": nombre(info.get("sharesOutstanding")),
            "vente_a_decouvert_pct": None if decouvert is None else round(decouvert * 100, 2),
            **compter_achats(liste),
            "transactions_dirigeants": None if liste is None else liste[:20],
            "documents_sec": essayer("documents SEC", lambda: documents(t), None),
            "sources_en_erreur": erreurs}


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # un demi-caractère reçu d'une source ne perd pas tout le reste
    try:
        p = argparse.ArgumentParser(exit_on_error=False)
        sous = p.add_subparsers(dest="cmd", required=True)
        sous.add_parser("news", exit_on_error=False).add_argument("ticker", nargs="?")
        sous.add_parser("essais", exit_on_error=False).add_argument("--jours", type=int, default=120)
        sous.add_parser("contrats", exit_on_error=False).add_argument("--jours", type=int, default=14)
        sous.add_parser("recherche", exit_on_error=False).add_argument("requete", nargs="?")
        sous.add_parser("sante", exit_on_error=False).add_argument("ticker")
        a = vars(p.parse_args())
        sortie = {"news": news, "essais": essais, "contrats": contrats, "recherche": recherche,
                  "sante": sante}[a.pop("cmd")](**a)
        print(json.dumps(sortie, ensure_ascii=False, allow_nan=False))
    except Exception as e:
        print(json.dumps({"ok": False, "erreur": str(e)}, ensure_ascii=False))
        sys.exit(1)


if __name__ == "__main__":
    main()
