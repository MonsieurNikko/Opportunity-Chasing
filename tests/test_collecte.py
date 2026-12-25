import json
from datetime import datetime, timedelta, timezone

from backend.outils import collecte

JOUR = datetime.now(timezone.utc)


def element(titre, theme="science", nature="nouvelle", source="A", decalage=0):
    return dict(titre=titre, theme=theme, nature=nature, source=source, url="https://x.test/" + source,
                date=(JOUR + timedelta(days=decalage)).isoformat(timespec="seconds"))


def test_lecteurs_dates():
    oms = collecte.lire_oms('{"value":[{"Title":"Foyer","UrlName":"f","PublicationDateAndTime":"2026-12-24T08:41:53Z"}]}')
    assert oms[0]["url"].endswith("/f") and oms[0]["nature"] == "nouvelle"
    vols = collecte.lire_lancements(json.dumps({"results": [{"name": "Vol", "net": "2027-01-02T10:00:00Z", "url": "https://x.test/1"}] * 9}))
    assert len(vols) == 4 and vols[0]["nature"] == "a_venir"


def test_paris_utiles_les_plus_joues_et_jamais_comme_nouvelle():
    def pari(titre, categorie, volume, prix="0.4200"):
        return {"title": titre, "category": categorie, "series_ticker": "KX",
                "markets": [{"close_time": "2027-01-02T00:00:00Z", "volume_fp": volume, "last_price_dollars": prix}]}
    lus = collecte.lire_kalshi(json.dumps({"events": [
        pari("Peu joué", "Economics", "1"), pari("Match", "Sports", "999"), pari("Très joué", "Politics", "50"), {"title": "Vide", "category": "World"}]}))
    assert [x["titre"] for x in lus] == ["Très joué (parieurs : 42 % de oui)", "Peu joué (parieurs : 42 % de oui)"]
    assert {x["nature"] for x in lus} == {"pari"}


def test_collecte_garde_les_dates_utiles_et_signale_les_pannes(monkeypatch):
    lignes = [dict(element("Bonne"), date=JOUR), element("Vieille", decalage=-20), element("Future", nature="a_venir", decalage=30),
              element("Passée", nature="a_venir", decalage=-5), dict(element("Sans date"), date=None), dict(element("Http"), url="http://x.test"),
              element("Contrat", nature="contrat", decalage=-3)]
    monkeypatch.setattr(collecte, "flux_du_catalogue", lambda _: 1 / 0)
    monkeypatch.setattr(collecte, "telecharger", lambda *_: (lignes, ["source en panne"], 4))
    c = collecte.collecter_large()
    assert [x["titre"] for x in c["elements"]] == ["Bonne", "Future", "Contrat"]
    assert "source en panne" in c["sources_en_erreur"] and any("catalogue" in e for e in c["sources_en_erreur"])


def test_archive_sans_doublon_et_nettoyage_a_60_jours(tmp_path):
    autre = tmp_path / "carnet.jsonl"
    autre.write_text("à garder", encoding="utf-8")
    vieux, recent = JOUR - timedelta(days=61), JOUR - timedelta(days=59)
    collecte.archiver([element("Ancienne"), element("Ancienne 2", "climat")], tmp_path, vieux)
    collecte.archiver([element("Récente")], tmp_path, recent)
    with (tmp_path / f"{recent.date()}.jsonl").open("a", encoding="utf-8") as f:
        f.write("{abîmé\n")
    assert [x["titre"] for x in collecte.archiver([element("Récente"), element("Neuve")], tmp_path, JOUR)] == ["Neuve"]
    assert not (tmp_path / f"{vieux.date()}.jsonl").exists() and (tmp_path / f"{recent.date()}.jsonl").exists()
    assert collecte.lire_totaux(tmp_path) == {str(vieux.date()): {"science": 1, "climat": 1}}
    assert autre.read_text(encoding="utf-8") == "à garder"


def test_choix_varie_utile_et_sans_place_perdue():
    lot = [element(f"Rice exports ban number{i} zone{i}", "climat") for i in range(9)] + [element("Season 5 trailer", "culture"), element("Film studio merger", "culture")]
    lot += [element(f"Vote{i}", "pari", "pari", decalage=9) for i in range(20)] + [element("Fed", "dates", "a_venir", decalage=2)]
    r = collecte.choisir(lot, maximum=18)
    assert sum(x["nature"] == "pari" for x in r) == collecte.RESERVES["pari"] and r[0]["titre"] == "Fed"
    nouvelles = [x for x in r if x["nature"] == "nouvelle"]
    assert len(nouvelles) == 7 and [x["theme"] for x in nouvelles[:4]] == ["climat", "culture"] * 2  # les places vides de l'avenir reviennent aux nouvelles
    assert nouvelles[1]["titre"] == "Film studio merger" and nouvelles[0]["urls"] and nouvelles[0]["nombre_de_sources"] == 1
    assert r == collecte.choisir(lot[::-1], maximum=18)


def test_nouvelle_confirmee_gardee_une_fois_avec_ses_sources():
    r = collecte.choisir([element("Ormuz blocage des pétroliers", source=s) | {"titre": f"Ormuz blocage des pétroliers {s}"} for s in ("Un", "Deux", "Trois")])
    assert len(r) == 1 and r[0]["nombre_de_sources"] == 3 and len(r[0]["urls"]) == 3


def test_archiver_ignore_nom_invalide_et_dossier_date(tmp_path):
    invalide = tmp_path / "0000-ab-cd.jsonl"
    invalide.write_text(json.dumps(element("Ignoré")) + "\n", encoding="utf-8")
    dossier_date = tmp_path / "2020-01-01.jsonl"
    dossier_date.mkdir()
    nouveaux = collecte.archiver([element("Ignoré")], tmp_path, JOUR)
    assert [x["titre"] for x in nouveaux] == ["Ignoré"]
    assert invalide.exists() and dossier_date.is_dir()


def test_lire_contrats_desactive_tickers(monkeypatch):
    appels = []

    def faux_contrats(**kw):
        appels.append(kw)
        return {"contrats": []}

    monkeypatch.setattr(collecte, "contrats", faux_contrats)
    assert collecte.lire_contrats(None, None) == []
    assert appels == [{"avec_tickers": False}]


def test_places_gardees_pour_les_sources_de_terrain():
    jour = datetime.now(timezone.utc).isoformat()
    element = lambda theme, i: dict(titre=f"{theme} sujet{i} unique{i}{theme}", theme=theme, source=f"s{theme}", url=f"https://{theme}.test/{i}", date=jour, nature="nouvelle")
    tout = [element(t.replace("_", "x") if t == "monde" else t, i) for t in ("monde", "ia_tech", "regles", "terrain_sante") for i in range(150)]
    themes = [x["theme"] for x in collecte.choisir(tout)]
    assert len(themes) == 250 and sum(t in collecte.TERRAIN for t in themes) == collecte.PLACES_TERRAIN
    assert len(collecte.choisir([x for x in tout if x["theme"] == "regles"])) == 150  # rien d'autre : aucune place perdue


def test_regles_americaines_sans_avis_locaux():
    regle = lambda t: {"title": t, "publication_date": "2026-12-23", "html_url": "https://www.federalregister.gov/d/1"}
    lues = collecte.lire_regles(json.dumps({"results": [regle("Airworthiness Directives; Boeing"), regle("Critical Minerals Export Rule")]}))
    assert [x["titre"] for x in lues] == ["Critical Minerals Export Rule"]
