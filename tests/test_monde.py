"""Extraits des flux publics, sans accès au réseau."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from backend.outils import veille


def test_catalogue_et_tri_des_conflits(monkeypatch, tmp_path):
    catalogue = tmp_path / "catalogue.ts"
    flux = {nom: [{"name": nom, "url": f"https://{nom}.test"}] for nom in ("crisis", "politics", "middleeast")}
    catalogue.write_text("export const C = " + json.dumps({"variantFeeds": {"full": flux}}), encoding="utf-8")
    monkeypatch.setattr(veille, "CATALOGUE", catalogue)
    maintenant = datetime.now(timezone.utc)

    def lire(url, **options):
        titre = url.split("//")[1].split(".")[0]
        if titre not in flux:
            raise OSError("panne")
        items = [f"<item><title>Frappe {titre} {i}</title><link>{url}</link>"
                 f"<pubDate>{(maintenant - timedelta(hours=i)).isoformat()}</pubDate></item>" for i in range(8)]
        return ("<rss>" + "".join(reversed(items)) + "</rss>").encode()

    monkeypatch.setattr(veille, "lire", lire)
    sortie = veille.news()
    conflits = sortie["monde"]["conflits"]
    assert len(conflits) == 6 and {a["source"] for a in conflits} == {"crisis", "middleeast"}
    assert [a["titre"][-1] for a in conflits] == list("001122")
    assert sortie["couverture"]["flux_ok"] == 3


def test_panne_du_monde_et_panne_des_news_sont_distinctes(monkeypatch, tmp_path):
    monkeypatch.setattr(veille, "CATALOGUE", tmp_path / "absent")
    monkeypatch.setattr(veille, "yahoo_news", lambda t: [])
    maintenant = datetime.now(timezone.utc).isoformat()

    def lire(url, **options):
        if domaine not in url:
            raise OSError("panne")
        return f"<rss><item><title>Fuite</title><link>https://x.test</link><pubDate>{maintenant}</pubDate></item></rss>".encode()

    monkeypatch.setattr(veille, "lire", lire)
    domaine = "google"
    sortie = veille.news("BTC-EUR")
    assert sortie["monde"] == {} and sortie["articles"][0]["titre"] == "Fuite"
    domaine = "therecord"
    with pytest.raises(RuntimeError, match="toutes les sources ont échoué"):
        veille.news("BTC-EUR")


def test_news_monde(monkeypatch, tmp_path):
    maintenant = datetime.now(timezone.utc)
    ms = int(maintenant.timestamp() * 1000)
    jour = 86_400_000
    monkeypatch.setattr(veille, "CATALOGUE", tmp_path / "absent")
    monkeypatch.setattr(veille, "yahoo_news", lambda t: [])

    def rss(titre, url="https://exemple.fr", age=0):
        date = maintenant - timedelta(days=age)
        return f"<item><title>{titre}</title><link>{url}</link><pubDate>{date.isoformat()}</pubDate></item>"

    def lire(url, **options):
        if "google" in url:
            return f"<rss>{rss('Cours')}</rss>".encode()
        assert options["timeout"] <= 10
        if "bbc" in url:
            return f"<rss>{rss('Missile strike')}{rss('Festival')}{rss('Invasion', age=4)}</rss>".encode()
        if "therecord" in url:
            raise OSError("panne")
        if "databreaches" in url:
            return f"<rss>{rss('Fuite')}{rss('Lien dangereux', 'javascript:1')}</rss>".encode()
        if "usgs" in url:
            lignes = [{"properties": {"mag": m, "time": ms - age * jour, "alert": alerte, "title": str(m),
                                      "place": "Tokyo", "url": "https://usgs.gov/"}}
                      for m, age, alerte in [(5, 0, None), (6, 1, None), (7, 6, None), (4.9, 2, "red"), (8, 8, None)]]
        elif "gdacs" in url:
            assert options["maxi"] > 6_120_847
            lignes = [{"properties": {"alertlevel": niveau, "iscurrent": actif, "name": niveau,
                                      "fromdate": "2026-01-01T10:00:00", "url": {"report": "http://gdacs.org/"}}}
                      for niveau, actif in [("Orange", "true"), ("Red", "false"), ("Green", "true")]]
        elif "arcgis" in url:
            lignes = [{"attributes": {"eventname": nom, "fromdate": ms - 50 * jour, "todate": fin}}
                      for nom, fin in [("Ancien", ms - 31 * jour), ("Récent", ms - jour), ("En cours", None)]]
        elif "hormuz" in url:
            return json.dumps({"s": ["Golfe", "X" * 400], "t": {"c": ["ts", "place", "text"], "k": [1, 2],
                               "r": [[ms // 1000, 0, 1], [(ms - 8 * jour) // 1000, 0, 1]]}}).encode()
        else:
            raise AssertionError(url)
        return json.dumps({"features": lignes}).encode()

    monkeypatch.setattr(veille, "lire", lire)
    sortie = veille.news("BTC-EUR")
    monde = sortie["monde"]
    assert [a["titre"] for a in monde["conflits"]] == ["Missile strike"]
    assert [a["titre"] for a in monde["cyber"]] == ["Fuite"]
    assert any("The Record" in e and "panne" in e for e in sortie["sources_en_erreur"])
    assert [a["gravite"] for a in monde["seismes"]] == [7, 6, 4.9]
    assert [a["gravite"] for a in monde["catastrophes"]] == ["Orange"]
    assert {a["titre"] for a in monde["ports"]} == {"Récent", "En cours"}
    navire, = monde["navires"]
    assert (navire["source"], navire["lieu"], navire["titre"]) == ("UKMTO", "Golfe", "X" * 300)


def test_ligne_mal_formee_doublon_gdacs_et_urls_sures(monkeypatch, tmp_path):
    maintenant = datetime.now(timezone.utc)
    ms = int(maintenant.timestamp() * 1000)
    monkeypatch.setattr(veille, "CATALOGUE", tmp_path / "absent")
    monkeypatch.setattr(veille, "yahoo_news", lambda t: [])
    url_longue = "https://news.google.com/rss/articles/" + "a" * 500

    def lire(url, **options):
        if "google" in url:
            return f"<rss><item><title>Cours</title><link>https://x.test</link><pubDate>{maintenant.isoformat()}</pubDate></item></rss>".encode()
        if "bbc" in url:
            return (f"<rss><item><title>Missile strike</title><link>{url_longue}</link>"
                    f"<pubDate>{maintenant.isoformat()}</pubDate></item></rss>").encode()
        if "therecord" in url or "databreaches" in url:
            mauvais = ("javascript:1", "https://user:pass@x.test", "https://:80/a", 'https://x.test/"a',
                       "https://x.test/" + "b" * 2001)
            items = "".join(f"<item><title>T{i}</title><link>{u}</link><pubDate>{maintenant.isoformat()}</pubDate></item>"
                            for i, u in enumerate(mauvais))
            return f"<rss>{items}</rss>".encode()
        if "usgs" in url:
            lignes = [{"properties": {"mag": 6.5, "time": "cassé", "title": "bad", "url": "https://usgs.gov/"}},
                      {"properties": {"mag": True, "time": ms, "title": "bool", "url": "https://usgs.gov/"}},
                      {"properties": {"mag": 6.2, "time": ms, "title": "Bon séisme", "url": "https://usgs.gov/ok"}}]
        elif "gdacs" in url:
            ok = {"properties": {"alertlevel": "Orange", "iscurrent": "true", "name": "Cyclone",
                                 "fromdate": "2026-01-01T10:00:00", "url": {"report": "https://gdacs.org/1"}}}
            lignes = [{"properties": {"alertlevel": "Red", "iscurrent": "true", "name": "Cassé",
                                      "fromdate": "pas-une-date", "url": None}}, ok, ok]
        elif "arcgis" in url:
            lignes = [{"attributes": {"eventname": "Cassé", "fromdate": None, "todate": "x"}},
                      {"attributes": {"eventname": "Port actif", "fromdate": ms, "todate": None}}]
        elif "hormuz" in url:
            return json.dumps({"s": ["Golfe", "Incident valide"],
                               "t": {"c": ["ts", "place", "text"], "k": [1, 2],
                                     "r": [[ms // 1000, -1, 1], [ms // 1000, 99, 1], ["bad", 0, 1],
                                           [ms // 1000, 0, 1]]}}).encode()
        else:
            raise AssertionError(url)
        return json.dumps({"features": lignes}).encode()

    monkeypatch.setattr(veille, "lire", lire)
    monde = veille.news("BTC-EUR")["monde"]
    assert monde["conflits"][0]["url"] == url_longue
    assert "cyber" not in monde
    assert [a["titre"] for a in monde["seismes"]] == ["Bon séisme"]
    assert [a["titre"] for a in monde["catastrophes"]] == ["Cyclone"]
    assert [a["titre"] for a in monde["ports"]] == ["Port actif"]
    assert [a["titre"] for a in monde["navires"]] == ["Incident valide"]


def test_un_demi_caractere_ne_perd_pas_les_news(monkeypatch, capfdbinary):
    monkeypatch.setattr(veille, "news", lambda ticker: {"ok": True, "titre": "s\ud800isme"})
    monkeypatch.setattr(veille.sys, "argv", ["veille", "news"])
    monkeypatch.setattr(veille.sys, "stdout", open(1, "w", encoding="utf-8", closefd=False))
    veille.main()
    veille.sys.stdout.flush()
    assert json.loads(capfdbinary.readouterr().out)["titre"] == "s?isme"


def test_les_conflits_ne_sont_pas_lus_deux_fois_en_meme_temps(monkeypatch):
    ordre = []
    monkeypatch.setattr(veille, "actualites", lambda t: ordre.append("news") or {"sources_en_erreur": []})
    monkeypatch.setattr(veille, "monde", lambda: ordre.append("monde") or ({}, []))
    veille.news()
    assert ordre == ["news", "monde"]
