"""Signaux publics pour lancer une recherche, sans jugement ni IA."""
import argparse
import json
import re
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from backend.outils.veille import (CATALOGUE, EN_PLUS, SECOURS, borner_texte,
                                  flux_du_catalogue, google, hacker_news, lien_web, lire,
                                  lire_date, parse_rss, telecharger)

THEMES_RARES = ('ia_tech', 'science_sante', 'energie', 'matieres', 'marches')
MOTS_VIDES = set('the a an and of to in on for with by from as is at its it after over new says said le la les de des du un une et en pour sur dans'.split())
COMMUNAUTES = [
    ('communaute', 'ApeWisdom', 'https://apewisdom.io/api/v1.0/filter/all-stocks/page/1'),
    ('communaute', 'Hacker News', 'https://hn.algolia.com/'),
    ('communaute', 'Google Trends', 'https://trends.google.com/trending/rss?geo=US'),
]
CLINIQUE = 'https://clinicaltrials.gov/api/v2/studies'


def https(url):
    return lien_web(url) and url.startswith('https://')


def utc(date):
    return date.astimezone(timezone.utc) if date.tzinfo else date.replace(tzinfo=timezone.utc)


def regrouper(articles, maintenant):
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
        if not a['titre'] or not a['source'] or not maintenant - timedelta(days=3) <= date <= maintenant + timedelta(hours=1):
            continue
        cle = re.sub(r'\W+', ' ', a['titre'].casefold()).strip()
        tokens = set(cle.split()) - MOTS_VIDES
        i = len(groupes)
        parents.append(i)
        groupes.append((a, cle))
        mots.append(tokens)
        candidats = Counter(j for mot in tokens for j in index[mot])
        for j, commun in candidats.items():
            if cle == groupes[j][1] or (commun >= 3 and commun / len(tokens | mots[j]) >= 0.6):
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
            if not any(n.casefold() in sources for n in noms):
                nom = min(noms)
                sources[nom.casefold()] = nom
        premier = groupe[0][0]
        sujet = dict(titre=premier['titre'], sources=sorted(sources.values()), nombre=len(sources),
                     themes=sorted(themes), date=utc(premier['date']).isoformat(timespec='seconds'), liens=liens[:3])
        if len(sources) == 1:
            sujet['peu_repris'] = True
        sujets.append(sujet)
    sujets.sort(key=lambda s: (s['nombre'], s['date'], s['titre']), reverse=True)
    retenus, compte = [], Counter()

    def retenir(s):
        if s not in retenus and len(retenus) < 40 and all(compte[t] < 6 for t in s['themes']):
            retenus.append(s)
            compte.update(s['themes'])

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
        if any(m in str(x.get(k, '')).lower() for k in ('instrument_type', 'instrument_class', 'asset_type', 'type', 'title', 'name')
               for m in ('etf', 'exchange traded fund', 'mutual fund', 'closed-end fund', 'investment fund')):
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
            date = lire_date(completion['date']).date()
            if titre and re.fullmatch(r'NCT\d{8}', nct) and aujourd_hui <= date <= fin:
                resultat.append(dict(date=date.isoformat(), quoi=borner_texte('Fin primaire Phase 3 : ' + titre),
                                     url='https://clinicaltrials.gov/study/' + nct, confirme=completion.get('type') == 'ACTUAL'))
        except (KeyError, TypeError, ValueError):
            continue
    if not resultat:
        raise ValueError('aucune date exploitable')
    return resultat


def signaux(jours=14):
    maintenant = datetime.now(timezone.utc)
    erreurs = []
    try:
        flux = flux_du_catalogue(CATALOGUE) + EN_PLUS
    except Exception as e:
        erreurs.append(f'catalogue : {e}')
        flux = SECOURS + EN_PLUS + [('matieres', 'Google News matieres', google('critical minerals supply chain'))]
    flux = [f for f in flux if https(f[2])]

    def lecteur(theme, source, url, timeout):
        if theme == 'communaute':
            return communaute(source, url, timeout, maintenant - timedelta(days=jours))
        if theme == 'agenda':
            return agenda_clinique(url, timeout, maintenant.date(), jours)
        articles = parse_rss(lire(url, timeout=timeout, maxi=2_000_000), theme, source)
        if not articles:
            raise ValueError('aucun article date')
        return sorted(articles, key=lambda a: utc(a['date']), reverse=True)[:100]

    lignes, pannes, reussies = telecharger(COMMUNAUTES + [('agenda', 'ClinicalTrials.gov', CLINIQUE)] + flux, 40, lecteur)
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

