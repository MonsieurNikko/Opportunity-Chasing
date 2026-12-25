"""Collecte large pour Radar, sans IA : tout ce que les sources gratuites donnent, gardé sur ce PC, puis trié.

    python -m backend.outils.collecte --lignes --sans-archive"""
import argparse
import json
import re
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from backend.chemins import CATALOGUE, DATA
from backend.journal import ecrire
from backend.outils import signaux
from backend.outils.veille import (EN_PLUS, SECOURS, borner_texte, contrats, flux_du_catalogue,
                                   google, hacker_news, lire, parse_rss, telecharger)

AGE, FUTUR, GARDE = timedelta(days=14), timedelta(days=400), timedelta(days=60)
FLUX_LARGES = [
    ("culture", "Variety", "https://variety.com/feed/"),
    ("culture", "Billboard", "https://www.billboard.com/feed/"),
    ("culture", "GamesIndustry.biz", "https://www.gamesindustry.biz/feed"),
    ("culture", "The Art Newspaper", "https://www.theartnewspaper.com/rss.xml"),
    ("culture", "Google News sport", google("sports business deal OR rights", jours=7)),
    ("societe", "Google News société", google("demographic trend OR housing OR labor study", jours=14)),
    ("societe", "The Conversation", "https://theconversation.com/global/articles.atom"),
    ("climat", "Carbon Brief", "https://www.carbonbrief.org/feed/"),
    ("climat", "Google News climat", google("drought OR flood crops OR supply", jours=7)),
    ("science", "ScienceDaily", "https://www.sciencedaily.com/rss/top.xml"),
    ("science", "MIT Technology Review", "https://www.technologyreview.com/feed/"),
    ("banques_centrales", "Banque d'Angleterre", "https://www.bankofengland.co.uk/rss/news"),
    ("banques_centrales", "Banque du Japon", "https://www.boj.or.jp/en/rss/whatsnew.xml"),
    ("banques_centrales", "BRI", "https://www.bis.org/doclist/cbspeeches.rss"),
    ("banques_centrales", "Google News BCE", google("site:ecb.europa.eu", jours=14)),
    ("entreprises", "SEC", "https://www.sec.gov/news/pressreleases.rss"),
    ("entreprises", "PR Newswire", "https://www.prnewswire.com/rss/news-releases-list.rss"),
    ("entreprises", "Google News contrats", google("company signs contract OR acquisition OR recall")),
    ("monde", "Google News pénuries", google("pénurie OR grève OR sécheresse", jours=7, langue="fr")),
    # Presse de métier et sources officielles : ce que lisent les gens du secteur, avant les grands journaux.
    ("terrain_energie", "Utility Dive", "https://www.utilitydive.com/feeds/news/"),
    ("terrain_energie", "World Nuclear News", "https://www.world-nuclear-news.org/rss"),
    ("terrain_transport", "gCaptain", "https://gcaptain.com/feed/"),
    ("terrain_transport", "Hellenic Shipping News", "https://www.hellenicshippingnews.com/feed/"),
    ("terrain_transport", "Supply Chain Dive", "https://www.supplychaindive.com/feeds/news/"),
    ("terrain_sante", "BioPharma Dive", "https://www.biopharmadive.com/feeds/news/"),
    ("terrain_sante", "Agence européenne des médicaments", "https://www.ema.europa.eu/en/news.xml"),
    ("terrain_puces", "Semiconductor Engineering", "https://semiengineering.com/feed/"),
    ("terrain_puces", "DatacenterDynamics", "https://www.datacenterdynamics.com/en/rss/"),
    ("regles", "Commission européenne", "https://ec.europa.eu/commission/presscorner/api/rss?language=en"),
    ("regles", "OMC", "https://www.wto.org/library/rss/latest_news_e.xml"),
]
TERRAIN = {"terrain_energie", "terrain_transport", "terrain_sante", "terrain_puces", "regles"}
PLACES_TERRAIN = 60  # sur 250 : sans places gardées, les grands journaux prennent tout
REGLES = ("https://www.federalregister.gov/api/v1/documents.json?per_page=100&order=newest&conditions[type][]=RULE&conditions[type][]=PRORULE"
          "&fields[]=title&fields[]=publication_date&fields[]=html_url")
REGLES_LOCALES = re.compile(r"(?i)airworthiness|airspace|safety zone|drawbridge|regatta|hearing|correction|fisher|air (?:quality|plan)|nondiscrimination|tribal")
OMS = "https://www.who.int/api/news/diseaseoutbreaknews?$top=20&$orderby=PublicationDateAndTime%20desc"
LANCEMENTS = "https://ll.thespacedevs.com/2.2.0/launch/upcoming/?limit=20&mode=list"
KALSHI = "https://api.elections.kalshi.com/trade-api/v2/events?limit=200&status=open&with_nested_markets=true"
PARIS_UTILES = {"Economics", "Politics", "World", "Companies", "Financials", "Climate and Weather", "Health"}
MACRO = re.compile(r"(?i)\b(cpi|gdp|rate decision|interest rate|non-?farm|payrolls|unemployment rate|retail sales|pmi|industrial (?:output|production))\b")
PAYS = {"US": "États-Unis", "EU": "zone euro", "EMU": "zone euro", "CN": "Chine", "JP": "Japon", "GB": "Royaume-Uni", "DE": "Allemagne", "FR": "France", "IN": "Inde"}
RESERVES = {"a_venir": 36, "pari": 10, "contrat": 4}
# Mots qui annoncent souvent un effet sur l'argent d'un secteur. Un titre sans eux passe après, il n'est pas jeté.
EFFET = re.compile(r"(?i)\b(ban(?:s|ned)?|tariffs?|sanctions?|shortages?|surplus|record|approv\w+|recalls?|law|bill|rules?|regulat\w+|lawsuit|antitrust|strikes?|blockade|war|ceasefire|truce|"
                   r"pric(?:es?|ing)|inflation|rates?|demand|supply|exports?|imports?|production|output|capacity|invest\w*|acqui\w+|merger|ipo|bankrupt\w*|layoffs?|sales|revenue|forecasts?|"
                   r"outlook|deal|contract|patent|breakthrough|launch\w*|study|trend|decline|surge\w*|drought|flood\w*|outbreak|by 20[2-5]\d|20(?:2[7-9]|[345]\d)|billion|trillion|bn|"
                   r"pénurie|interdi\w+|loi|hausse|baisse|milliards?|sécheresse|prix)\b")
SANS_EFFET = re.compile(r"(?i)\b(sponsored|expressions? of interest|end-of-year|first look|trailer|season \d|premiere|where to watch|how to|what is|explained|meaning|interview|horoscope|recap|gift|obituary|shares? (?:may|look)|"
                        r"bargain|should you|buy now|top \d+ stocks?|better buy|price target|communes?|métro|tcl|lignes? [a-z]\b|netflow|minutes of the meeting|reference rates?)\b")


def _date(x):
    if isinstance(x, str):
        x = datetime.fromisoformat(x.replace("Z", "+00:00"))
    if not isinstance(x, datetime):
        raise ValueError("date absente")
    return (x if x.tzinfo else x.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def lire_oms(texte):
    return [dict(titre=x["Title"], theme="sante", source="OMS", date=x["PublicationDateAndTime"], nature="nouvelle",
                 url="https://www.who.int/emergencies/disease-outbreak-news/item/" + x["UrlName"]) for x in json.loads(texte)["value"]]


def lire_lancements(texte):
    return [dict(titre="Lancement spatial prévu : " + x["name"], theme="espace", source="The Space Devs", date=x["net"], nature="a_venir",
                 url=x["url"]) for x in json.loads(texte)["results"][:4]]


def lire_kalshi(texte):
    """Un pari est une opinion chiffrée : la probabilité vient des parieurs, jamais d'un fait."""
    r = []
    evenements = json.loads(texte)["events"]
    evenements.sort(key=lambda e: -sum(float(m.get("volume_fp") or 0) for m in e.get("markets") or []))  # les plus joués d'abord
    for e in evenements:
        marches = e.get("markets") or []
        if e.get("category") not in PARIS_UTILES or not marches:
            continue
        titre = e["title"]
        prix = marches[0].get("last_price_dollars")
        if len(marches) == 1 and prix and 0 < float(prix) < 1:
            titre += f" (parieurs : {round(float(prix) * 100)} % de oui)"
        r.append(dict(titre=titre, theme="pari", source="Kalshi", date=marches[0]["close_time"], nature="pari",
                      url="https://kalshi.com/markets/" + e["series_ticker"].lower()))
    return r[:RESERVES["pari"]]


def lire_agenda(lecteur):
    def lire_dates(url, timeout):
        return [dict(titre=x["quoi"], theme="dates_officielles", source="Calendrier officiel", date=x["date"], nature="a_venir", url=x["url"])
                for x in lecteur(url, timeout, datetime.now(timezone.utc).date(), 90)]
    return lire_dates


def lire_contrats(_, __):
    return [dict(titre=f"Contrat public américain : {x['entreprise']}, {x['montant_usd'] / 1e6:.0f} millions de dollars, {borner_texte(x['description'])[:80]}",
                 theme="contrats", source=x["agence"] or "USAspending", date=x["date"], nature="contrat", url=x["url"])
            for x in contrats(avec_tickers=False)["contrats"][:RESERVES["contrat"]] if x["entreprise"] and x["montant_usd"]]


def lire_hn(_, __):
    return [{**x, "theme": "technologie", "nature": "nouvelle"} for x in hacker_news("", datetime.now(timezone.utc) - timedelta(days=7))]


def lire_calendriers(_, __):
    """Résultats des grandes entreprises et chiffres économiques à venir, d'après Yahoo."""
    import yfinance as yf
    jour, r = date.today(), []
    for symbole, x in yf.Calendars(start=jour, end=jour + timedelta(days=45)).get_earnings_calendar(limit=100).iterrows():
        r.append(dict(titre=f"Résultats prévus : {x['Company']} ({symbole})", theme="resultats", source="Yahoo", nature="a_venir",
                      date=x["Event Start Date"].to_pydatetime(), url=f"https://finance.yahoo.com/quote/{symbole}"))
    for debut in range(0, 42, 7):  # 100 lignes au plus par demande : une semaine à la fois
        for nom, x in yf.Calendars(start=jour + timedelta(days=debut), end=jour + timedelta(days=debut + 7)).get_economic_events_calendar(limit=100).iterrows():
            if x["Region"] in PAYS and MACRO.search(nom):
                r.append(dict(titre=f"Chiffre attendu, {PAYS[x['Region']]} : {nom.strip(' *')}", theme="dates_economiques", source="Yahoo", nature="a_venir",
                              date=x["Event Time"].to_pydatetime(), url="https://finance.yahoo.com/calendar/economic"))
    return r


def lire_regles(texte):
    """Règles publiées ou proposées par l'État américain, sans les avis purement locaux."""
    return [dict(theme="regles", source="Federal Register", nature="nouvelle", titre=x["title"], date=x["publication_date"], url=x["html_url"])
            for x in json.loads(texte)["results"] if not REGLES_LOCALES.search(x["title"])]


def telecharge(lecteur):
    return lambda url, timeout: lecteur(lire(url, timeout=timeout, maxi=5_000_000))


# (thème, nom, adresse) -> lecteur(adresse, délai) ; le nom choisit le lecteur
DATEES = {
    "OMS": (OMS, telecharge(lire_oms)), "Lancements": (LANCEMENTS, telecharge(lire_lancements)), "Kalshi": (KALSHI, telecharge(lire_kalshi)),
    "Règles américaines": (REGLES, telecharge(lire_regles)),
    "Fed, réunions": (signaux.FOMC, lire_agenda(signaux.agenda_fomc)), "BEA": (signaux.BEA + "full", lire_agenda(signaux.agenda_bea)),
    "BEA, année suivante": (signaux.BEA + "next-year", lire_agenda(signaux.agenda_bea)),
    "Contrats publics": ("https://api.usaspending.gov/", lire_contrats), "Hacker News": ("https://hn.algolia.com/", lire_hn),
    "Calendriers Yahoo": ("https://finance.yahoo.com/calendar/", lire_calendriers),
}


def collecter_large(duree=30):
    maintenant, erreurs = datetime.now(timezone.utc), []
    try:
        flux = flux_du_catalogue(CATALOGUE)
    except Exception as e:
        erreurs.append(f"catalogue : {e}")
        flux = SECOURS
    flux = list({f[2]: f for f in [*flux, *EN_PLUS, *signaux.FLUX_MACRO, *FLUX_LARGES] if f[2].startswith("https://")}.values())

    def lecteur(theme, source, url, timeout):
        if theme == "datee":
            return DATEES[source][1](url, timeout)
        articles = parse_rss(lire(url, timeout=timeout, maxi=2_000_000), theme, source)
        if not articles:
            raise ValueError("aucun article daté")
        return [{**a, "nature": "nouvelle"} for a in articles]

    lus, pannes, reussies = telecharger([("datee", nom, url) for nom, (url, _) in DATEES.items()] + flux, duree, lecteur)
    elements = []
    for x in lus:
        try:
            jour, titre = _date(x["date"]), borner_texte(x["titre"])
        except (ValueError, KeyError, TypeError):
            continue
        # une date sans heure vaut toute la journée
        permis = (maintenant - timedelta(days=1) <= jour <= maintenant + FUTUR if x["nature"] in ("a_venir", "pari")
                  else maintenant - AGE <= jour <= maintenant + timedelta(hours=1))
        if titre and permis and signaux.https(x["url"]):
            elements.append(dict(titre=titre, theme=x["theme"], source=borner_texte(x["source"]), url=x["url"],
                                 date=jour.isoformat(timespec="seconds"), nature=x["nature"]))
    return {"elements": elements, "sources_en_erreur": [borner_texte(e) for e in erreurs + pannes], "sources_lues": reussies}


def _cle(x):
    return re.sub(r"\W+", " ", unicodedata.normalize("NFKC", x).casefold()).strip()


def archiver(elements, dossier=None, maintenant=None):
    """Garde chaque nouvelle une seule fois, un fichier par jour, et efface les fichiers de plus de 60 jours.

    Avant d'effacer un jour, son total par thème passe dans totaux.json : les changements lents restent mesurables."""
    dossier, maintenant = Path(dossier or DATA / "signaux"), maintenant or datetime.now(timezone.utc)
    dossier.mkdir(parents=True, exist_ok=True)
    limite, vus, totaux = (maintenant - GARDE).date().isoformat(), set(), lire_totaux(dossier)
    perimes = []
    for f in sorted(dossier.glob("????-??-??.jsonl")):
        if f.is_symlink() or not f.is_file():
            continue
        try:
            date.fromisoformat(f.stem)
        except ValueError:
            continue
        compte = Counter()
        for x in lire_jour(f):
            vus.add((_cle(x["titre"]), x["source"]))
            compte[x["theme"]] += 1
        if f.stem < limite:
            totaux[f.stem] = dict(compte)
            perimes.append(f)
    if perimes:
        ecrire(dossier / "totaux.json", json.dumps(totaux, ensure_ascii=False))
        for f in perimes:
            f.unlink(missing_ok=True)
    nouveaux = []
    for x in elements:
        cle = (_cle(x["titre"]), x["source"])
        if cle not in vus:
            vus.add(cle)
            nouveaux.append(x)
    with (dossier / f"{maintenant.date()}.jsonl").open("a", encoding="utf-8", newline="") as f:
        f.writelines(json.dumps(x, ensure_ascii=False) + "\n" for x in nouveaux)
    return nouveaux


def lire_jour(fichier):
    """Une ligne abîmée, par une coupure de courant par exemple, est ignorée."""
    with fichier.open(encoding="utf-8") as f:
        for ligne in f:
            try:
                x = json.loads(ligne)
                if x["titre"] and x["source"] and x["theme"]:
                    yield x
            except (ValueError, KeyError, TypeError):
                continue


def lire_totaux(dossier):
    try:
        t = json.loads((dossier / "totaux.json").read_text(encoding="utf-8"))
        return t if isinstance(t, dict) else {}
    except (OSError, ValueError):
        return {}


def interet(g):
    """Plus de journaux et des mots d'argent d'abord ; publicité, conseils et nouvelles locales à la fin."""
    titre = g["titre"]
    lisible = sum(c.isascii() or c in "àâäçéèêëîïôöùûüÿœ’‘“”€£–—…" for c in titre) >= 0.9 * len(titre)
    return min(g["nombre"], 6) + min(len(set(m.lower() for m in EFFET.findall(titre))), 3) * 2 - 6 * bool(SANS_EFFET.search(titre)) - 8 * (not lisible)


def choisir(elements, maximum=250):
    """Les lignes données à l'IA : des places pour l'avenir, puis chaque thème à tour de rôle."""
    maintenant = datetime.now(timezone.utc)
    natures = defaultdict(list)
    for x in elements:
        natures[x["nature"]].append(x)
    retenus = []
    for nature, places in RESERVES.items():
        uniques = {_cle(x["titre"]): x for x in sorted(natures[nature], key=lambda x: (x["date"], x["titre"]), reverse=True)}
        par_theme = defaultdict(list)
        for x in sorted(uniques.values(), key=lambda x: (x["date"], x["titre"])):  # le plus proche d'abord
            par_theme[x["theme"]].append(dict(x, urls=[x["url"]], nombre_de_sources=1))
        retenus += a_tour_de_role(par_theme, places)
    sujets = signaux.regrouper([{**x, "date": _date(x["date"])} for x in natures["nouvelle"]], maintenant, AGE.days, limite=False)
    par_theme = defaultdict(list)
    for g in sujets:
        theme = min(g["themes"], key=lambda t: (t == "crypto", t))  # une nouvelle générale lue aussi par la crypto n'en est pas une
        par_theme[theme].append(dict(titre=g["titre"], theme=theme, interet=interet(g), source=g["sources"][0], urls=g["liens"], date=g["date"],
                                              nature="nouvelle", nombre_de_sources=g["nombre"]))
    # Dans un thème : deux nouvelles confirmées par plusieurs journaux, puis une peu reprise.
    for theme, xs in par_theme.items():
        xs.sort(key=lambda x: x["date"], reverse=True)
        xs.sort(key=lambda x: -x.pop("interet"))
        connus, rares = [x for x in xs if x["nombre_de_sources"] > 1], [x for x in xs if x["nombre_de_sources"] == 1]
        par_theme[theme] = [x for i in range(len(xs)) for x in (*connus[2 * i:2 * i + 2], *rares[i:i + 1])]
    places = maximum - len(retenus)
    retenus += a_tour_de_role({t: xs for t, xs in par_theme.items() if t in TERRAIN}, min(PLACES_TERRAIN, places // 2))
    retenus += a_tour_de_role({t: xs for t, xs in par_theme.items() if t not in TERRAIN}, maximum - len(retenus))
    # places encore libres : le terrain qui n'a pas été pris
    return retenus + [x for t in sorted(TERRAIN & set(par_theme)) for x in par_theme[t] if x not in retenus][:maximum - len(retenus)]


def a_tour_de_role(par_theme, places):
    files, r = [list(par_theme[t]) for t in sorted(par_theme)], []
    while len(r) < places and any(files):
        for f in files:
            if f and len(r) < places:
                r.append(f.pop(0))
    return r


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--lignes", action="store_true")
    p.add_argument("--sans-archive", action="store_true")
    a = p.parse_args()
    debut = time.monotonic()
    c = collecter_large()
    retenus = choisir(c["elements"])
    if not a.sans_archive:
        archiver(c["elements"])
    print(json.dumps({"secondes": round(time.monotonic() - debut, 1), "sources_lues": c["sources_lues"], "elements": len(c["elements"]),
                      "retenus": len(retenus), "caracteres": sum(len(x["titre"]) for x in retenus), "pannes": c["sources_en_erreur"]}, ensure_ascii=False, indent=1))
    if a.lignes:
        for x in retenus:
            print(x["date"][:10], x["theme"], x["nature"], x["nombre_de_sources"], "|", x["titre"][:160])


if __name__ == "__main__":
    main()
