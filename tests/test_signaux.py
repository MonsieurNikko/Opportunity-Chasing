import json
from datetime import datetime, timedelta, timezone

import pytest

from backend.outils import signaux

MAINTENANT = datetime(2026, 12, 24, tzinfo=timezone.utc)


def article(titre, source, theme='ia_tech', age=0):
    return dict(titre=titre, source=source, theme=theme,
                date=MAINTENANT - timedelta(days=age), url='https://example.org/' + source)


def test_regroupement_et_sources():
    articles = [article('Nvidia launches new Blackwell chips', 'A'),
                article('Nvidia launches new Blackwell chips', 'B'),
                article('Nvidia launches Blackwell chips for servers', 'C'),
                article('Nvidia launches Blackwell chips for servers today', 'C'),
                article('Nvidia launches Blackwell chips yesterday', 'D', age=4)]
    sujets = signaux.regrouper(articles, MAINTENANT)
    assert sujets == signaux.regrouper(articles[::-1], MAINTENANT)
    assert len(sujets) == 1
    assert sujets[0]['nombre'] == 2
    assert len(sujets[0]['sources']) == 2
    assert len(sujets[0]['liens']) <= 3


def test_quotas():
    articles = [article(f'Conflict{i}', 'A', 'geopolitique') for i in range(50)]
    articles += [article('Quantum breakthrough', 'B', 'ia_tech')]
    sujets = signaux.regrouper(articles, MAINTENANT)
    assert len(sujets) <= 40
    assert sum('geopolitique' in s['themes'] for s in sujets) <= 6
    assert any(s.get('peu_repris') and 'ia_tech' in s['themes'] for s in sujets)


def test_panne_et_reponse_malformee(monkeypatch, tmp_path):
    monkeypatch.setattr(signaux, 'CATALOGUE', tmp_path / 'absent')
    monkeypatch.setattr(signaux, 'SECOURS', [])
    monkeypatch.setattr(signaux, 'EN_PLUS', [])
    monkeypatch.setattr(signaux, 'hacker_news', lambda *args: [{'titre': 'New chip', 'score': 120}])

    def lire(url, **options):
        if 'trends.google' in url:
            raise OSError('panne')
        if 'apewisdom' in url:
            return b'{"results": {"ticker": "AAPL"}}'
        if 'clinicaltrials' in url:
            return b'{"studies": []}'
        return b'<rss><channel><item><title>Semiconductors</title><link>http://unsafe.test</link></item></channel></rss>'

    monkeypatch.setattr(signaux, 'lire', lire)
    sortie = signaux.signaux()
    assert sortie['ok']
    assert {e['source'] for e in sortie['communautes']} == {'Hacker News'}
    assert all(e['preuve'] is False for e in sortie['communautes'])
    assert all('url' not in e for e in sortie['communautes'])
    assert sortie['agenda'] == []
    for source in ('Google Trends', 'ApeWisdom', 'ClinicalTrials.gov'):
        assert any(source in erreur for erreur in sortie['sources_en_erreur'])


def test_relais_bruit_et_sujets_distincts():
    articles = [article('Nvidia launches Blackwell chips servers', 'CNBC'), article('Nvidia launches Blackwell chips servers now', 'CNBC.com'),
                article('Nvidia launches Blackwell chips for servers here', 'Yahoo Finance'), article('INVESTOR ALERT: law firm probes Nvidia', 'PR Newswire'),
                article('3 reasons to buy Nvidia stock', 'D'), article('3 reasons to buy Apple stock', 'E')]
    sujets = signaux.regrouper(articles, MAINTENANT)
    assert [(s['nombre'], len(s['sources'])) for s in sujets] == [(1, 1)]


def test_une_nouvelle_confirmee_passe_avant_les_rares():
    mots = ['alpha', 'bravo', 'charlie', 'delta', 'echo', 'foxtrot', 'golf']
    articles = [article(f'{m} chip plant opening {m}{x}', x) for m in mots for x in ('A1', 'B1')] + [article(f'{m}rare', 'C1') for m in mots]
    sujets = signaux.regrouper(articles, MAINTENANT)
    assert sum(s['nombre'] == 2 for s in sujets) == 4 and sum(s.get('peu_repris', False) for s in sujets) == 2


def test_communaute_et_agenda(monkeypatch):
    lignes = [dict(ticker='BIG', name='Grande', mentions=100, mentions_24h_ago=99), dict(ticker='UP', name='Metformin Co', mentions='30', mentions_24h_ago='1'),
              dict(ticker='SPY', name='S&P 500 ETF Trust', mentions=90, mentions_24h_ago=1)]
    monkeypatch.setattr(signaux, 'lire', lambda *a, **k: json.dumps({'results': lignes}))
    assert [e['ticker'] for e in signaux.communaute('ApeWisdom', 'https://x.test', 5, MAINTENANT)] == ['UP', 'BIG']
    etudes = [{'protocolSection': {'identificationModule': {'nctId': f'NCT0000000{i}', 'briefTitle': 'Essai'},
                                   'statusModule': {'primaryCompletionDateStruct': {'date': d}}}} for i, d in enumerate(('2026-12-23', '2026-12-30', '2027-01', '2027-09'))]
    monkeypatch.setattr(signaux, 'lire', lambda *a, **k: json.dumps({'studies': etudes}))
    assert [e['date'] for e in signaux.agenda_clinique('https://x.test', 5, MAINTENANT.date(), 30)] == ['2026-12-30', '2027-01']


def test_calendrier_fomc_conserve_l_annee_et_le_mois(monkeypatch):
    html = """<h4><a>2026 FOMC Meetings</a></h4>
    <div class="fomc-meeting__month"><strong>January</strong></div>
    <div class="fomc-meeting__date">27-28</div>
    <h4><a>2027 FOMC Meetings</a></h4>
    <div class="fomc-meeting__month"><strong>January</strong></div>
    <div class="fomc-meeting__date">26-27</div>
    <div class="fomc-meeting__month"><strong>March</strong></div>
    <div class="fomc-meeting__date">16-17*</div>"""
    monkeypatch.setattr(signaux, "lire", lambda *a, **k: html.encode())
    agenda = signaux.agenda_fomc("https://example.org/fomc", 5, MAINTENANT.date(), 90)
    assert [e["date"] for e in agenda] == ["2027-01-27", "2027-03-17"]
    assert all(not e["confirme"] and e["type"] == "macro" for e in agenda)


def test_calendrier_fomc_mois_a_cheval(monkeypatch):
    html = """<h4><a>2027 FOMC Meetings</a></h4>
    <div class="fomc-meeting__month"><strong>Apr/May</strong></div>
    <div class="fomc-meeting__date">30-1</div>"""
    monkeypatch.setattr(signaux, "lire", lambda *a, **k: html.encode())
    agenda = signaux.agenda_fomc("https://example.org/fomc", 5, datetime(2027, 4, 1).date(), 90)
    assert agenda[0]["date"] == "2027-05-01"


def test_calendrier_bea_associe_date_et_publication(monkeypatch):
    html = """<th id="year">Year 2027</th>
      <tr><td><div class="release-date">January 28</div></td>
      <td class="release-title other">Personal Income and Outlays, December 2026</td></tr>
      <tr><td><div class="release-date">January 29</div></td>
      <td class="release-title">GDP by County</td></tr>
      <tr><td><div class="release-date">February 25</div></td>
      <td class="release-title">Gross Domestic Product, 4th Quarter 2026</td></tr>"""
    monkeypatch.setattr(signaux, "lire", lambda *a, **k: html.encode())
    agenda = signaux.agenda_bea("https://example.org/bea", 5, MAINTENANT.date(), 90)
    assert [e["date"] for e in agenda] == ["2027-01-28", "2027-02-25"]
    assert "Personal Income and Outlays" in agenda[0]["quoi"]
    assert not agenda[0]["confirme"]


def test_calendrier_bea_illisible_est_signale(monkeypatch):
    for html in ("<p>Accueil</p>", "<th>Year 2027</th><tr><td>January 28</td></tr>"):
        monkeypatch.setattr(signaux, "lire", lambda *a, **k: html.encode())
        with pytest.raises(ValueError):
            signaux.agenda_bea("https://example.org/bea", 5, MAINTENANT.date(), 90)
