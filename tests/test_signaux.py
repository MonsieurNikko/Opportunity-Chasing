from datetime import datetime, timedelta, timezone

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
