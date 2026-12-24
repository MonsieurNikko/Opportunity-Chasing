from datetime import datetime, timezone
from io import BytesIO
import socket

import pytest

from backend import radar
from backend.outils import documents, signaux, veille


def test_extrait_de_flux_associe_a_sa_source():
    xml = b"""<rss><channel><item><title>Results</title>
      <link>https://example.org/results</link><pubDate>Thu, 24 Dec 2026 10:00:00 GMT</pubDate>
      <description><![CDATA[<p>Revenue increased to 42 million dollars.</p><script>noise</script>]]></description>
      </item></channel></rss>"""
    articles = veille.parse_rss(xml, "marches", "Example", avec_extraits=True)
    sujets = signaux.regrouper(articles, datetime(2026, 12, 24, 11, tzinfo=timezone.utc))
    assert sujets[0]["extraits"] == {"https://example.org/results": "Revenue increased to 42 million dollars."}


def test_page_html_selectionne_les_paragraphes_pertinents():
    page = b"<nav>Menu</nav><script>Fake</script><article><p>Unrelated introduction.</p><p>Revenue rose by 42 million dollars.</p></article>"
    assert documents.extrait(page, "text/html", "revenue", maximum=45) == "Revenue rose by 42 million dollars."


def test_extrait_pdf_textuel():
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    page = writer.add_blank_page(200, 200)
    police = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                               NameObject("/Subtype"): NameObject("/Type1"),
                               NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): police})})
    flux = DecodedStreamObject()
    flux.set_data(b"BT /F1 12 Tf 10 100 Td (Revenue 42 million) Tj ET")
    page[NameObject("/Contents")] = flux
    fichier = BytesIO()
    writer.write(fichier)
    assert documents.extrait(fichier.getvalue(), "application/pdf", "revenue") == "Revenue 42 million"


@pytest.mark.parametrize("url", ["http://example.org/", "https://127.0.0.1/", "https://[::1]/",
                                 "https://example.org:8443/", "https://user:pass@example.org/"])
def test_url_non_publique_refusee_avant_connexion(url):
    with pytest.raises(ValueError):
        documents.telecharger(url, timeout=1)


def test_resolution_dns_mixte_refusee(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443)),
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.1", 443))])
    with pytest.raises(ValueError, match="non publique"):
        documents.telecharger("https://example.org/", timeout=1)


def test_recherche_rss_ciblee_recupere_le_lien_de_lediteur(monkeypatch):
    from urllib.parse import quote

    url = "https://example.org/actualite"
    lien = "https://www.bing.com/news/apiclick.aspx?url=" + quote(url, safe="")
    date = datetime.now(timezone.utc).isoformat()
    xml = f"""<rss><channel><item><title>Micron results 5G</title><link>{lien}</link>
    <pubDate>{date}</pubDate><description>Revenue of 42 million dollars.</description></item></channel></rss>"""
    monkeypatch.setattr(radar, "lire", lambda *a, **k: xml.encode())
    sujets = radar.recherche_cible(["micron", "5g"])
    assert sujets[0]["liens"] == [url]
    assert "5g" in radar.termes_question("Micron 5G et IA")
    assert "ia" in documents.mots("L'IA")


def test_telechargement_avec_url_accentuee(monkeypatch):
    from unittest.mock import MagicMock

    monkeypatch.setattr(documents, "adresse_publique",
                        lambda hote: (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443)))
    monkeypatch.setattr(documents.socket, "socket", lambda *a: MagicMock())
    connexion = MagicMock()
    reponse = connexion.getresponse.return_value.__enter__.return_value
    reponse.status = 200
    reponse.length = 0
    reponse.getheader.side_effect = lambda name, default="": "text/html" if name == "Content-Type" else default
    reponse.read1.side_effect = [b"<p>Texte</p>", b""]
    monkeypatch.setattr(documents.http.client, "HTTPSConnection", lambda *a, **k: connexion)
    monkeypatch.setattr(documents.ssl, "create_default_context", lambda: MagicMock())
    documents.telecharger("https://exemple.fr/économie?q=énergie")
    assert connexion.request.call_args.args[1] == "/%C3%A9conomie?q=%C3%A9nergie"


def test_preparation_limite_les_telechargements_et_reutilise_les_extraits(monkeypatch):
    liens = [f"https://example.org/{i}" for i in range(10)]
    collecte = {"sujets": [{"titre": f"Micron results {i}" if i >= 2 else "Other", "liens": [lien]}
                           for i, lien in enumerate(liens)]}
    collecte["sujets"][-1]["titre"] = "Micron results guidance"
    collecte["sujets"][-2]["extraits"] = {liens[-2]: "Existing detail. " * 40}
    appels = []

    def telecharger(url, timeout):
        appels.append(url)
        return b"<p>Official results published on December 24.</p>", "text/html"

    monkeypatch.setattr(documents, "telecharger", telecharger)
    resultat = radar.preparer("Micron results guidance", collecte)
    assert len(appels) == 6 and liens[-1] in appels and liens[-2] not in appels
    assert not set(appels) & set(liens[:2])
    assert resultat["documents_web"][liens[-1]] == "Official results published on December 24."
    assert "documents_web" not in collecte
