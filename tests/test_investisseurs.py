import json
import time
from datetime import date, timedelta
from types import SimpleNamespace

from backend.outils import investisseurs

EXTRAIT_REEL = """<table class="tinytable">
<tr style="background:#dfffdf"><td align=right>M</td><td align=right><div><a href="/BPRE">2026-12-23 18:45:17</a></div></td><td align=right><div>2026-12-21</div></td><td><b> <a href="/BPRE" onmouseover="Tip('<img src=\\'https://www.profitspi.com/stock/stock-charts.ashx?chart=BPRE&v=stock-chart&vs=637453390322078326\\' alt=\\'\\' width=\\'360px\\' height=\\'280px\\'>', DELAY, 1)" onmouseout="UnTip()">BPRE</a></b></td><td><a href="/BPRE">Bluerock Private Real Estate Fund</a></td><td><a href="/industry/Closed-End-Funds/0">Closed-End Funds</a></td><td>3</td><td>P - Purchase</td><td align=right>$12.36</td><td align=right>+4,476,379</td><td align=right>4,707,173</td><td align=right>>999%</td><td align=right>+$55,315,518</td><td align=right></td><td align=right></td><td align=right></td><td align=right></td></tr>
<tr style="background:#e7ffe7"><td align=right>M</td><td align=right><div><a href="/NXRT">2026-12-23 16:15:25</a></div></td><td align=right><div>2026-12-17</div></td><td><b> <a href="/NXRT" onmouseover="Tip('<img src=\\'https://www.profitspi.com/stock/stock-charts.ashx?chart=NXRT&v=stock-chart&vs=637453390322078326\\' alt=\\'\\' width=\\'360px\\' height=\\'280px\\'>', DELAY, 1)" onmouseout="UnTip()">NXRT</a></b></td><td><a href="/NXRT">Nexpoint Residential Trust, Inc.</a></td><td><a href="/industry/Real-Estate-Investment-Trusts/6798">Real Estate Investment Trusts</a></td><td>3</td><td>P - Purchase</td><td align=right>$16.22</td><td align=right>+53,848</td><td align=right>4,217,506</td><td align=right>+1%</td><td align=right>+$873,388</td><td align=right></td><td align=right></td><td align=right></td><td align=right></td></tr>
</table>"""


def _row(ticker="XYZ", company="XYZ Corp", industry="Technology", kind="P - Purchase", trade="2026-12-20", filing="2026-12-21 18:45:17", count="3", value="$1,234"):
    cells = ["", filing, trade, f'<a href="/{ticker}">{ticker}</a>', company, industry, count, kind,
             "$10", "100", "1000", "10%", value, "", "", "", ""]
    return "<tr>" + "".join(f"<td>{x}</td>" for x in cells) + "</tr>"


def test_lire_groupes_extrait_reel():
    lignes = investisseurs.lire_groupes(EXTRAIT_REEL)
    assert len(lignes) == 1
    assert lignes[0] == {
        "ticker": "NXRT",
        "entreprise": "Nexpoint Residential Trust, Inc.",
        "industrie": "Real Estate Investment Trusts",
        "personnes": 3,
        "montant_usd": 873388,
        "date_operation": "2026-12-17",
        "date_publique": "2026-12-23",
    }


def test_lire_groupes_ignore_ticker_piege_ventes_fonds_et_lignes_cassees():
    html = ('<table class="tinytable">' + _row().replace('<td><a href="/XYZ">XYZ</a></td>',
        '<td onmouseover="<a href=\'/EVIL\'>EVIL</a>"><a href="/XYZ">XYZ</a></td>') +
        _row(kind="S - Sale") + _row(company="ABC ETF") + _row(industry="Closed-End Funds") +
        "<tr><td>broken</td></tr></table>")
    lignes = investisseurs.lire_groupes(html)
    assert len(lignes) == 1
    assert lignes[0]["ticker"] == "XYZ"
    assert lignes[0]["personnes"] == 3 and lignes[0]["montant_usd"] == 1234
    assert lignes[0]["date_publique"] == "2026-12-21"


def test_confirmer_agregat_personnes_montants_et_date(monkeypatch):
    hier = (date.today() - timedelta(days=1)).isoformat()
    auj = date.today().isoformat()
    vieux = (date.today() - timedelta(days=50)).isoformat()
    achats = [
        {"date": hier, "nom": "Ada", "poste": "CEO", "type": "achat_marche", "texte": "Purchase", "montant": 100},
        {"date": auj, "nom": "Ada", "poste": "CEO", "type": "achat_marche", "texte": "Purchase", "montant": 50},
        {"date": hier, "nom": "Ben", "poste": "CFO", "type": "achat_marche", "texte": "Purchase", "montant": 300},
        {"date": auj, "nom": "Bob", "poste": "CTO", "type": "attribution", "texte": "Stock Award", "montant": 0},
        {"date": auj, "nom": "Cam", "poste": "COO", "type": "vente", "texte": "Sale", "montant": 10},
        {"date": vieux, "nom": "Dan", "poste": "Dir", "type": "achat_marche", "texte": "Purchase", "montant": 999},
    ]
    monkeypatch.setattr(investisseurs, "transactions", lambda t: achats)
    import yfinance
    monkeypatch.setattr(yfinance, "Ticker", lambda ticker: SimpleNamespace())
    ligne = {"ticker": "XYZ", "entreprise": "XYZ", "industrie": "Tech", "personnes": 9,
             "montant_usd": 99999, "date_operation": "2026-12-01", "date_publique": "2026-12-23"}
    resultat = investisseurs.confirmer(ligne)
    assert resultat["personnes"] == 2
    assert resultat["montant_usd"] == 450
    assert resultat["date_operation"] == auj
    assert resultat["date_publique"] == "2026-12-23"
    assert resultat["noms"] == [
        {"nom": "Ben", "poste": "CFO", "montant_usd": 300, "date": hier},
        {"nom": "Ada", "poste": "CEO", "montant_usd": 150, "date": auj},
    ]
    assert resultat["url"].endswith("/XYZ/insider-transactions")


def test_confirmer_moins_de_deux_personnes_rend_none(monkeypatch):
    auj = date.today().isoformat()
    achats = [
        {"date": auj, "nom": "Ada", "poste": "CEO", "type": "achat_marche", "texte": "Purchase", "montant": 100},
        {"date": auj, "nom": "Ada", "poste": "CEO", "type": "achat_marche", "texte": "Purchase", "montant": 200},
    ]
    monkeypatch.setattr(investisseurs, "transactions", lambda t: achats)
    import yfinance
    monkeypatch.setattr(yfinance, "Ticker", lambda ticker: SimpleNamespace())
    assert investisseurs.confirmer({"ticker": "XYZ"}) is None


def test_collecter_ordre_stable_erreur_et_delai(monkeypatch, tmp_path):
    auj = date.today().isoformat()
    pistes = [
        {"ticker": "A", "entreprise": "A", "industrie": "Tech", "personnes": 2, "montant_usd": 100,
         "date_operation": auj, "date_publique": auj},
        {"ticker": "B", "entreprise": "B", "industrie": "Tech", "personnes": 8, "montant_usd": 50,
         "date_operation": auj, "date_publique": auj},
        {"ticker": "C", "entreprise": "C", "industrie": "Tech", "personnes": 4, "montant_usd": 200,
         "date_operation": auj, "date_publique": auj},
    ]
    monkeypatch.setattr(investisseurs, "lire", lambda *a, **k: b"ok")
    monkeypatch.setattr(investisseurs, "lire_groupes", lambda x: pistes)

    def confirmer(ligne):
        if ligne["ticker"] == "B":
            raise RuntimeError("Yahoo arrêté")
        if ligne["ticker"] == "C":
            time.sleep(0.05)
            return {**ligne, "personnes": 4, "montant_usd": 500, "noms": [], "url": "https://example.test"}
        return {**ligne, "personnes": 2, "montant_usd": 100, "noms": [], "url": "https://example.test"}

    monkeypatch.setattr(investisseurs, "confirmer", confirmer)
    cache = tmp_path / "inv.json"
    resultat = investisseurs.collecter(maximum=1, duree=2, fichier=cache)
    assert [x["ticker"] for x in resultat["lignes"]] == ["C"]
    assert resultat["date_liste"] == auj
    assert "Yahoo B" in resultat["sources_en_erreur"][0]
    assert json.loads(cache.read_text(encoding="utf-8"))["date"] == auj


def test_collecter_rend_la_main_apres_duree(monkeypatch, tmp_path):
    auj = date.today().isoformat()
    pistes = [{"ticker": "LENT", "entreprise": "L", "industrie": "Tech", "personnes": 3,
               "montant_usd": 100, "date_operation": auj, "date_publique": auj}]
    monkeypatch.setattr(investisseurs, "lire", lambda *a, **k: b"ok")
    monkeypatch.setattr(investisseurs, "lire_groupes", lambda x: pistes)
    monkeypatch.setattr(investisseurs, "confirmer", lambda ligne: time.sleep(2))
    debut = time.monotonic()
    resultat = investisseurs.collecter(maximum=5, duree=0.2, fichier=tmp_path / "inv.json")
    ecoule = time.monotonic() - debut
    assert ecoule < 1.0
    assert resultat["lignes"] == []
    assert resultat["date_liste"] == ""
    assert any("durée" in e for e in resultat["sources_en_erreur"])


def test_collecter_repli_sur_cache_recent(monkeypatch, tmp_path):
    hier = (date.today() - timedelta(days=1)).isoformat()
    cache = tmp_path / "inv.json"
    cache.write_text(json.dumps({"date": hier, "lignes": [{"ticker": "OLD", "personnes": 3}]}), encoding="utf-8")
    monkeypatch.setattr(investisseurs, "lire", lambda *a, **k: (_ for _ in ()).throw(TimeoutError("lent")))
    resultat = investisseurs.collecter(fichier=cache)
    assert [x["ticker"] for x in resultat["lignes"]] == ["OLD"]
    assert resultat["date_liste"] == hier
    assert any("OpenInsider" in e for e in resultat["sources_en_erreur"])


def test_collecter_ignore_cache_trop_vieux_et_abime(monkeypatch, tmp_path):
    vieux = (date.today() - timedelta(days=8)).isoformat()
    monkeypatch.setattr(investisseurs, "lire", lambda *a, **k: (_ for _ in ()).throw(TimeoutError("lent")))
    cache_vieux = tmp_path / "vieux.json"
    cache_vieux.write_text(json.dumps({"date": vieux, "lignes": [{"ticker": "OLD"}]}), encoding="utf-8")
    assert investisseurs.collecter(fichier=cache_vieux)["lignes"] == []
    assert investisseurs.collecter(fichier=cache_vieux)["date_liste"] == ""

    cache_abime = tmp_path / "abime.json"
    cache_abime.write_text("{pas du json", encoding="utf-8")
    resultat = investisseurs.collecter(fichier=cache_abime)
    assert resultat["lignes"] == [] and resultat["date_liste"] == ""
