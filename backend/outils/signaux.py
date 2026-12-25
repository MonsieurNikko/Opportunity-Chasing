"""Signaux publics pour lancer une recherche, sans jugement ni IA."""
import argparse
import json
import re
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from html import unescape

from backend.outils.veille import (CATALOGUE, EN_PLUS, SECOURS, borner_texte,
                                  flux_du_catalogue, google, hacker_news, lien_web, lire,
                                  parse_rss, telecharger)

THEMES_RARES = ('ia_tech', 'science_sante', 'energie', 'matieres', 'marches', 'macro')
MOTS_VIDES = set('the a an and of to in on for with by from as is at its it after over new says said le la les de des du un une et en pour sur dans '
                'reasons buy sell stock stocks shares top best news today why how what this that will could'.split())
# Ils recopient les autres : seuls, ils valent une source ; à côté d'un vrai journal, ils ne comptent pas.
RELAIS = re.compile(r'yahoo|aol|msn|google news|newswire|business ?wire|accesswire|tradingview|seeking alpha', re.I)
BRUIT = re.compile(r'law firm|investor alert|shareholder alert|class action|lead plaintiff|year in review|in review$|'
                   r'most.clicked|\btop \d+\b|\b\d+ (best|stocks|things|reasons)\b|\bmy (daughter|son|husband|wife|mother|father|parents)\b|for retirement', re.I)
FONDS = re.compile(r'\b(etf|exchange traded fund|mutual fund|closed-end fund|investment fund)\b', re.I)
COMMUNAUTES = [
    ('communaute', 'ApeWisdom', 'https://apewisdom.io/api/v1.0/filter/all-stocks/page/1'),
    ('communaute', 'Hacker News', 'https://hn.algolia.com/'),
    ('communaute', 'Google Trends', 'https://trends.google.com/trending/rss?geo=US'),
]
CLINIQUE = 'https://clinicaltrials.gov/api/v2/studies'
FOMC = 'https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm'
BEA = 'https://www.bea.gov/news/schedule/'
FLUX_MACRO = [
    ('macro', 'Federal Reserve', 'https://www.federalreserve.gov/feeds/press_monetary.xml'),
]
POLITIQUE_MONETAIRE = re.compile(r'FOMC statement|economic projections|statement on monetary policy|outlook for economic activity', re.I)


def https(url):
    return lien_web(url) and url.startswith('https://')


def editeur(nom):
    return re.sub(r'^the |\.com$|\.co\.uk$| (news|world|business|markets|online)$', '', nom.casefold().removeprefix('www.')).strip()


def utc(date):
    return date.astimezone(timezone.utc) if date.tzinfo else date.replace(tzinfo=timezone.utc)


def regrouper(articles, maintenant, jours=3, *, limite=True):
    groupes, mots, index = [], [], defaultdict(list)
    articles = [{**a, 'titre': borner_texte(a['titre']), 'source': borner_texte(a['source'])} for a in articles]
    articles = sorted(articles, key=lambda a: (utc(a['date']), a['titre'], a['source'], a['theme'], a['url']), reverse=True)
    # Composantes connexes : chaque titre est comparé aux titres partageant des mots.
    parents = []

    def racine(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    for a in articles:
        date = utc(a['date'])
        horizon = max(jours, 45) if a['theme'] == 'macro' else jours
        if not a['titre'] or not a['source'] or BRUIT.search(a['titre']) or not maintenant - timedelta(days=horizon) <= date <= maintenant + timedelta(hours=1):
            continue
        cle = re.sub(r'\W+', ' ', a['titre'].casefold()).strip()
        tokens = set(cle.split()) - MOTS_VIDES
        i = len(groupes)
        parents.append(i)
        groupes.append((a, cle))
        mots.append(tokens)
        candidats = Counter(j for mot in tokens for j in index[mot])
        for j, commun in candidats.items():
            if cle == groupes[j][1] or (commun >= 3 and commun / len(tokens | mots[j]) >= 0.5):
                parents[racine(i)] = racine(j)
        for mot in tokens:
            index[mot].append(i)
        # Même les titres sans mot distinctif peuvent être identiques.
        if not tokens:
            for j in index[cle]:
                parents[racine(i)] = racine(j)
            index[cle].append(i)

    composantes = defaultdict(list)
    for i, entree in enumerate(groupes):
        composantes[racine(i)].append(entree)
    sujets = []
    for groupe in composantes.values():
        titres, sources, liens, themes = defaultdict(set), {}, [], set()
        for a, cle in groupe:
            titres[cle].add(a['source'])
            themes.add(a['theme'])
            if https(a['url']) and a['url'] not in liens:
                liens.append(a['url'])
        # Un titre syndiqué ne fournit qu'une voix, même sur plusieurs sites.
        for noms in sorted(titres.values(), key=lambda s: (len(s), sorted(s))):
            if not any(editeur(n) in sources for n in noms):
                nom = min(noms, key=lambda n: (bool(RELAIS.search(n)), n))
                sources[editeur(nom)] = nom
        directes = {k: n for k, n in sources.items() if not RELAIS.search(n)}
        sources = directes or dict(list(sources.items())[:1])
        premier = groupe[0][0]
        liens.sort(key=lambda lien: urllib.parse.urlsplit(lien).hostname == 'news.google.com')
        sujet = dict(titre=premier['titre'], sources=sorted(sources.values()), nombre=len(sources),
                     themes=sorted(themes), date=utc(premier['date']).isoformat(timespec='seconds'), liens=liens[:3])
        extraits = {a['url']: a['extrait'] for a, _ in groupe if a.get('extrait') and a['url'] in sujet['liens']}
        if extraits:
            sujet['extraits'] = extraits
        if len(sources) == 1:
            sujet['peu_repris'] = True
        sujets.append(sujet)
    sujets.sort(key=lambda s: (s['nombre'], s['date'], s['titre']), reverse=True)
    if not limite:
        return sujets
    retenus, compte = [], Counter()

    def retenir(s, maxi=6):
        if s not in retenus and len(retenus) < 40 and all(compte[t] < maxi for t in s['themes']):
            retenus.append(s)
            compte.update(s['themes'])

    for s in sujets:  # d'abord ce que plusieurs journaux confirment, en gardant deux places aux nouvelles peu reprises
        if s['nombre'] > 1:
            retenir(s, 4)
    for theme in THEMES_RARES:
        for s in [s for s in sujets if s['nombre'] == 1 and theme in s['themes']][:2]:
            retenir(s)
    for s in sujets:
        retenir(s)
    return sorted(retenus, key=lambda s: (s['nombre'], s['date'], s['titre']), reverse=True)


def entier(x):
    if type(x) is int and 0 <= x <= 10**12:
        return x
    if isinstance(x, str) and re.fullmatch(r'\d{1,12}', x):
        return int(x)
    raise ValueError('nombre invalide')


def communaute(source, url, timeout, depuis):
    if source == 'Hacker News':
        lignes = hacker_news(None, depuis)
    elif source == 'Google Trends':
        lignes = [{'titre': x.findtext('title'), 'url': x.findtext('link')}
                  for x in ET.fromstring(lire(url, timeout=timeout)).iter('item')]
    else:
        data = json.loads(lire(url, timeout=timeout))
        lignes = data['results']
    if not isinstance(lignes, list):
        raise ValueError('liste attendue')
    resultat = []
    for x in lignes:
        if not isinstance(x, dict):
            continue
        if FONDS.search(f"{x.get('title', '')} {x.get('name', '')}"):
            continue
        e = dict(source=source, preuve=False)
        titre = borner_texte(x.get('titre') or x.get('title') or x.get('name'))
        if titre:
            e['titre'] = titre
        if source == 'ApeWisdom':
            ticker = x.get('ticker')
            if not isinstance(ticker, str) or not re.fullmatch(r'[A-Za-z0-9.^=-]{1,20}', ticker):
                continue
            e['ticker'] = ticker.upper()
            try:
                e['mentions'] = entier(x['mentions'])
                e['mentions_24h_ago'] = entier(x['mentions_24h_ago'])
            except (KeyError, ValueError):
                continue
        elif not titre:
            continue
        if https(x.get('url')):
            e['url'] = x['url']
        if source == 'Hacker News':
            try:
                e['score'] = entier(x.get('score'))
            except ValueError:
                continue
        resultat.append(e)
    if not resultat:
        raise ValueError('aucun signal exploitable')
    if source == 'ApeWisdom':
        forts = sorted(resultat, key=lambda e: e['mentions'] - e['mentions_24h_ago'], reverse=True)[:5]
        populaires = sorted(resultat, key=lambda e: e['mentions'], reverse=True)
        resultat = forts + [e for e in populaires if e not in forts]
    return resultat[:15]


def agenda_clinique(url, timeout, aujourd_hui, jours):
    fin = aujourd_hui + timedelta(days=min(jours, 60))
    params = {'filter.advanced': 'AREA[Phase]PHASE3 AND AREA[LeadSponsorClass]INDUSTRY AND '
              f'AREA[PrimaryCompletionDate]RANGE[{aujourd_hui},{fin}]',
              'fields': 'NCTId,BriefTitle,PrimaryCompletionDate', 'pageSize': 1000}
    data = json.loads(lire(url + '?' + urllib.parse.urlencode(params), timeout=timeout))
    resultat = []
    for x in data['studies']:
        try:
            p = x['protocolSection']
            ident = p['identificationModule']
            nct = ident['nctId']
            titre = borner_texte(ident['briefTitle'])
            completion = p['statusModule']['primaryCompletionDateStruct']
            date = completion['date']  # parfois le mois seul : on le garde tel quel
            if titre and re.fullmatch(r'NCT\d{8}', nct) and re.fullmatch(r'\d{4}-\d\d(-\d\d)?', date) \
                    and str(aujourd_hui)[:len(date)] <= date <= str(fin)[:len(date)]:
                resultat.append(dict(date=date, quoi=borner_texte('Fin primaire Phase 3 : ' + titre),
                                     url='https://clinicaltrials.gov/study/' + nct, confirme=completion.get('type') == 'ACTUAL'))
        except (KeyError, TypeError, ValueError):
            continue
    if not resultat:
        raise ValueError('aucune date exploitable')
    return resultat


def agenda_fomc(url, timeout, aujourd_hui, jours):
    """Dates de fin des réunions programmées : les mois restent liés à leur année."""
    html = lire(url, timeout=timeout, maxi=2_000_000).decode("utf-8")
    annees = re.split(r"<h4[^>]*>\s*<a[^>]*>\s*(\d{4}) FOMC Meetings\s*</a>\s*</h4>", html, flags=re.I)
    mois = "January February March April May June July August September October November December".split()
    calendrier = []
    for annee, bloc in zip(annees[1::2], annees[2::2]):
        for periode, jours_reunion in re.findall(
                r'fomc-meeting__month[^>]*>\s*<strong>\s*([^<]+)</strong>\s*</div>\s*'
                r'<div[^>]*fomc-meeting__date[^>]*>\s*([\d\-–]+)\s*\*?\s*</div>', bloc, flags=re.I):
            try:
                numeros = [next(i for i, nom in enumerate(mois, 1)
                                if nom[:3].casefold() == m.strip()[:3].casefold())
                           for m in periode.strip().split("/")]
                annee_fin = int(annee) + (numeros[-1] < numeros[0])
                fin = date(annee_fin, numeros[-1],
                           int(re.split(r"[-–]", jours_reunion)[-1]))
            except (ValueError, StopIteration):
                continue
            if aujourd_hui <= fin <= aujourd_hui + timedelta(days=jours):
                calendrier.append(dict(date=fin.isoformat(), quoi="Réunion FOMC de la Fed (dernier jour prévu)",
                                       url=url, confirme=False, type="macro"))
    if not calendrier:
        raise ValueError("Aucune réunion FOMC exploitable")
    return calendrier


def agenda_bea(url, timeout, aujourd_hui, jours):
    """Dates des publications économiques importantes du calendrier officiel."""
    html = lire(url, timeout=timeout, maxi=2_000_000).decode("utf-8")
    annee = re.search(r'<th[^>]*>\s*Year (\d{4})\s*</th>', html, re.I)
    if not annee:
        raise ValueError("Année du calendrier BEA introuvable")
    calendrier, lignes_lues = [], 0
    mois = "January February March April May June July August September October November December".split()
    for ligne in re.findall(r"<tr\b[^>]*>(.*?)</tr>", html, re.S | re.I):
        publication = re.search(r'<td[^>]*\bclass="release-title[^"]*"[^>]*>(.*?)</td>', ligne, re.S | re.I)
        jour = re.search(r'<div[^>]*\bclass="release-date"[^>]*>\s*([A-Za-z]+)\s+(\d{1,2})\s*</div>', ligne, re.I)
        if not publication or not jour:
            continue
        lignes_lues += 1
        titre = borner_texte(unescape(re.sub(r"<[^>]*>", " ", publication[1])))
        if not titre.startswith(("Personal Income and Outlays", "Gross Domestic Product", "U.S. International Trade")):
            continue
        try:
            fin = date(int(annee[1]), mois.index(jour[1]) + 1, int(jour[2]))
        except ValueError:
            continue
        if aujourd_hui <= fin <= aujourd_hui + timedelta(days=jours):
            calendrier.append(dict(date=fin.isoformat(), quoi="Publication BEA : " + titre,
                                   url=url, confirme=False, type="macro"))
    if not lignes_lues:
        raise ValueError("Calendrier BEA illisible")
    return calendrier


def signaux(jours=14):
    maintenant = datetime.now(timezone.utc)
    erreurs = []
    try:
        flux = flux_du_catalogue(CATALOGUE) + EN_PLUS
    except Exception as e:
        erreurs.append(f'catalogue : {e}')
        flux = SECOURS + EN_PLUS + [('matieres', 'Google News matieres', google('critical minerals supply chain'))]
    flux = list({f[2]: f for f in flux if https(f[2])}.values())

    def lecteur(theme, source, url, timeout):
        if theme == 'communaute':
            return communaute(source, url, timeout, maintenant - timedelta(days=jours))
        if theme == 'agenda':
            return agenda_clinique(url, timeout, maintenant.date(), jours)
        if theme == 'agenda_macro':
            return agenda_fomc(url, timeout, maintenant.date(), 90)
        if theme == 'agenda_bea':
            return agenda_bea(url, timeout, maintenant.date(), 90)
        articles = parse_rss(lire(url, timeout=timeout, maxi=2_000_000), theme, source, avec_extraits=True)
        if not articles:
            raise ValueError('aucun article date')
        if theme == 'macro':
            articles = [a for a in articles if POLITIQUE_MONETAIRE.search(a['titre'])][:3]
        return sorted(articles, key=lambda a: utc(a['date']), reverse=True)[:100]

    agendas = [('agenda', 'ClinicalTrials.gov', CLINIQUE), ('agenda_macro', 'Federal Reserve', FOMC),
               ('agenda_bea', 'BEA', BEA + 'full')]
    if (maintenant.date() + timedelta(days=90)).year > maintenant.year:
        agendas.append(('agenda_bea', 'BEA (année suivante)', BEA + 'next-year'))
    lignes, pannes, reussies = telecharger(COMMUNAUTES + agendas + FLUX_MACRO + flux,
                                          40, lecteur)
    return dict(ok=bool(reussies), date=maintenant.isoformat(timespec='seconds'),
                sujets=regrouper([x for x in lignes if 'theme' in x], maintenant),
                communautes=[x for x in lignes if 'preuve' in x],
                agenda=sorted([x for x in lignes if 'confirme' in x], key=lambda x: x['date']),
                sources_en_erreur=[borner_texte(e) for e in erreurs + pannes])


def main():
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    p = argparse.ArgumentParser()
    p.add_argument('--jours', type=int, default=14, choices=range(1, 61), metavar='1-60')
    args = p.parse_args()
    print(json.dumps(signaux(args.jours), ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    main()

