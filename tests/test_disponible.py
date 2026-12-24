"""Tests hors ligne de la vérification sur la liste de Trade Republic.

Exécutés par pytest sur dossiers temporaires. Ni réseau ni PDF réel : le téléchargement,
l'extraction du texte et la recherche Yahoo sont simulés."""

from datetime import date, timedelta
import json

import pytest

from backend.outils import disponible, veille

TEXTE = """UNIVERS D'INVESTISSEMENT
ISIN Nom_____________________
US67066G1040 NVIDIA
US02079K3059 Alphabet (A)
FR0013154002 Sartorius Stedim Biotech
FR0000053381 Derichebourg
US00370M1036 Abivax (ADR)
CH0334081137 CRISPR Therapeutics
FR0000121014 LVMH Louis Vuitton Moet Hennessy
"""


class Recherche:
    """Remplace yf.Search : {isin: [symboles]}, ou une panne."""

    def __init__(self, reponses=None):
        self.reponses, self.demandes = reponses or {}, []

    def __call__(self, isin, **_):
        self.demandes.append(isin)
        if isinstance(self.reponses, Exception):
            raise self.reponses
        self.quotes = [s if isinstance(s, dict) else {"symbol": s} for s in self.reponses.get(isin, [])]
        return self


@pytest.fixture
def monde(monkeypatch, tmp_path):
    """Liste neuve à télécharger, recherche vide. Rend le compteur des téléchargements."""
    appels = []

    def lire(url, **options):
        appels.append((url, options))
        return b"%PDF-1.7 faux"

    monkeypatch.setattr(disponible, "LISTE_TR", tmp_path / "cache" / "liste.json")
    monkeypatch.setattr(disponible, "MIN_TITRES", 3)
    monkeypatch.setattr(disponible.veille, "lire", lire)
    monkeypatch.setattr(disponible, "extraire", lambda pdf: TEXTE)
    monkeypatch.setattr(disponible.yf, "Search", Recherche())
    monkeypatch.setattr(disponible.veille, "nom_entreprise", lambda t: pytest.fail("nom déjà donné"))
    return appels


def vieillir(jours):
    d = json.loads(disponible.LISTE_TR.read_text(encoding="utf-8"))
    d["date"] = str(date.today() - timedelta(days=jours))
    disponible.LISTE_TR.write_text(json.dumps(d), encoding="utf-8")


def test_lit_les_lignes_isin_nom():
    titres = disponible.lire_titres(TEXTE)
    assert len(titres) == 7 and titres[0] == ("US67066G1040", "NVIDIA")


@pytest.mark.parametrize("ticker, nom, isin", [
    ("NVDA", "NVIDIA Corporation", "US67066G1040"),
    ("GOOGL", "Alphabet Inc.", "US02079K3059"),
    ("ABVX", "Abivax S.A.", "US00370M1036"),
    ("CRSP", "CRISPR Therapeutics A/S", "CH0334081137"),  # « A/S » est une forme juridique
])
def test_nom_identique_suffit(monde, ticker, nom, isin):
    r = disponible.verifier(ticker, nom)
    assert (r["statut"], r["isin"], r["date"], r["url"]) == ("oui", isin, str(date.today()), disponible.URL)
    assert disponible.yf.Search.demandes == []
    assert monde[0][1]["maxi"] == disponible.MAX_OCTETS and monde[0][0].startswith("https://")


def test_isin_qui_rend_le_symbole(monde, monkeypatch):
    monkeypatch.setattr(disponible.yf, "Search", Recherche({"FR0000121014": ["MC.PA"]}))
    r = disponible.verifier("mc.pa", "LVMH Moët Hennessy - Louis Vuitton, Société Européenne")
    assert (r["statut"], r["isin"], r["nom"]) == ("oui", "FR0000121014", "LVMH Louis Vuitton Moet Hennessy")


def test_introuvable_quand_aucun_des_deux(monde):
    r = disponible.verifier("SRPT", "Sartorius AG")
    assert r["statut"] == "introuvable" and r["isin"] is None and r["date"]
    assert disponible.yf.Search.demandes == ["FR0013154002"]
    assert disponible.verifier("SLDB", "Solid Biosciences")["statut"] == "introuvable"


@pytest.mark.parametrize("nom", ["L'Alpha Liquide S.A.", "Koninklijke Alpha Liquide N.V."])
def test_un_article_en_tete_ne_cache_pas_le_titre(monde, monkeypatch, nom):
    monkeypatch.setattr(disponible, "extraire", lambda pdf: "FR0000120073 Alpha Liquide\nUS0000000001 Beta\nUS0000000002 Gamma")
    monkeypatch.setattr(disponible.yf, "Search", Recherche({"FR0000120073": ["AI.PA"]}))
    assert disponible.verifier("AI.PA", nom)["statut"] == "oui"


def test_un_sigle_est_cherche_en_premier(monde, monkeypatch):
    monkeypatch.setattr(disponible, "extraire", lambda pdf: TEXTE + "US8740391003 TSMC (ADR)\nUS0000000001 Taiwan Fund\n")
    monkeypatch.setattr(disponible.yf, "Search", Recherche({"US8740391003": ["TSM"]}))
    assert disponible.verifier("TSM", "Taiwan Semiconductor Manufacturing Company Limited")["nom"] == "TSMC (ADR)"
    assert disponible.yf.Search.demandes == ["US8740391003"]
    monkeypatch.setattr(disponible.yf, "Search", Recherche())  # Yahoo ne rend rien pour cet ISIN
    assert disponible.verifier("TSM", "Taiwan Semiconductor Manufacturing")["statut"] == "inconnu"
    for longname, statut in (("Taiwan Semiconductor Manufacturing Company Limited", "oui"), ("Taiwan Semiconductor Materials Co", "inconnu")):
        monkeypatch.setattr(disponible.yf, "Search", Recherche({"tsmc": [{"symbol": "TSMC34.SA", "longname": longname}]}))
        assert disponible.verifier("TSM", "Taiwan Semiconductor Manufacturing")["statut"] == statut
    memes = [{"symbol": "TSMC34.SA", "longname": "Taiwan Semiconductor Manufacturing"}]
    monkeypatch.setattr(disponible.yf, "Search", Recherche({"tsmc": memes}))
    for autre in ("TSMC Materials", "TSMC Holdings"):
        with pytest.raises(ValueError):
            disponible.chercher("TSM", "Taiwan Semiconductor Manufacturing", [("US0000000001", autre)])
    heure, lente = [0.0], Recherche({"tsmc": []})
    monkeypatch.setattr(disponible.time, "monotonic", lambda: heure[0])
    monkeypatch.setattr(disponible.yf, "Search", lambda q, timeout, **_: heure.__setitem__(0, heure[0] + min(7.4, timeout)) or lente(q))
    with pytest.raises(TimeoutError):
        disponible.chercher("TSM", "Taiwan Semiconductor Manufacturing", [(f"US000000000{i}", "TSMC") for i in range(6)])
    assert heure[0] <= disponible.DUREE_MAX


def test_un_nom_long_n_est_pas_un_sigle(monde, monkeypatch):
    autres = "".join(f"JP000000000{i} Pan{i}sonic\n" for i in range(7))
    monkeypatch.setattr(disponible, "extraire", lambda pdf: TEXTE + autres + "US6974351057 Palo Alto Networks (Reg.) B\n")
    monkeypatch.setattr(disponible.yf, "Search", Recherche({"US6974351057": ["PANW"]}))
    assert disponible.verifier("PANW", "Palo Alto Networks Inc")["isin"] == "US6974351057"
    assert disponible.yf.Search.demandes == ["US6974351057"]


def test_la_ligne_ordinaire_avant_le_certificat(monde, monkeypatch):
    monkeypatch.setattr(disponible, "extraire", lambda pdf: "CA67080A1093 NVIDIA (CDR)\n" + TEXTE)
    assert disponible.verifier("NVDA", "NVIDIA Corporation")["isin"] == "US67066G1040"


def test_cache_vide_refait(monde):
    disponible.verifier("NVDA", "NVIDIA")
    disponible.LISTE_TR.write_text(json.dumps({"date": str(date.today()), "titres": []}), encoding="utf-8")
    assert disponible.verifier("NVDA", "NVIDIA")["statut"] == "oui" and len(monde) == 2


def test_six_candidats_au_plus_les_plus_proches_d_abord(monde, monkeypatch):
    lignes = [f"US000000000{i} Alpha Produit{i}" for i in range(8)] + ["US0000000009 Alpha Metals Mining"]
    monkeypatch.setattr(disponible, "extraire", lambda pdf: "\n".join(lignes))
    disponible.verifier("X", "Alpha Metals Mining Trust")
    assert len(disponible.yf.Search.demandes) == 6 and disponible.yf.Search.demandes[0] == "US0000000009"


def test_panne_de_la_recherche(monde, monkeypatch):
    monkeypatch.setattr(disponible.yf, "Search", Recherche(OSError("coupé")))
    r = disponible.verifier("SRPT", "Sartorius AG")
    assert r["statut"] == "inconnu" and "coupé" in r["erreur"] and r["ok"] is True


def test_nom_introuvable(monde, monkeypatch):
    monkeypatch.setattr(disponible.veille, "nom_entreprise", lambda t: "")
    assert disponible.verifier("NVDA")["statut"] == "inconnu"


def test_crypto_sans_reseau(monde):
    assert disponible.verifier("BTC-EUR")["statut"] == "inconnu" and monde == []


def test_un_seul_telechargement_par_jour(monde):
    disponible.verifier("NVDA", "NVIDIA")
    disponible.verifier("NVDA", "NVIDIA")
    assert len(monde) == 1
    vieillir(1)
    disponible.verifier("NVDA", "NVIDIA")
    assert len(monde) == 2


@pytest.mark.parametrize("contenu, texte", [
    (OSError("coupé"), TEXTE),
    (b"<html>erreur</html>", TEXTE),
    (b"%PDF-1.7", "US67066G1040 NVIDIA\n"),  # liste trop courte
])
def test_telechargement_rate_garde_l_ancienne_moins_de_14_jours(monde, monkeypatch, contenu, texte):
    disponible.verifier("NVDA", "NVIDIA")
    avant = disponible.LISTE_TR.read_text(encoding="utf-8")

    def lire(url, **_):
        if isinstance(contenu, Exception):
            raise contenu
        return contenu

    monkeypatch.setattr(disponible.veille, "lire", lire)
    monkeypatch.setattr(disponible, "extraire", lambda pdf: texte)
    vieillir(13)
    r = disponible.verifier("NVDA", "NVIDIA")
    assert (r["statut"], r["date"]) == ("oui", str(date.today() - timedelta(days=13)))
    assert json.loads(disponible.LISTE_TR.read_text(encoding="utf-8"))["titres"] == json.loads(avant)["titres"]
    vieillir(14)
    r = disponible.verifier("NVDA", "NVIDIA")
    assert r["statut"] == "inconnu" and r["date"] is None and r["erreur"]


def test_sortie_json_et_ticker_invalide(monde, capsys, monkeypatch):
    monkeypatch.setattr("sys.argv", ["disponible", "NVDA", "--nom", "NVIDIA"])
    disponible.main()
    assert json.loads(capsys.readouterr().out)["statut"] == "oui"
    monkeypatch.setattr("sys.argv", ["disponible", "../x"])
    with pytest.raises(SystemExit):
        disponible.main()
    assert json.loads(capsys.readouterr().out)["ok"] is False
