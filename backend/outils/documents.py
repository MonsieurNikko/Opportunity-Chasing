"""Extraits courts de documents publics, sans appel à un modèle."""
import http.client
import io
import ipaddress
import re
import socket
import ssl
import time
from html.parser import HTMLParser
from email.message import Message
from urllib.parse import quote, urljoin, urlsplit


MAX_OCTETS = 2_000_000
MAX_TEXTE = 1500


class TexteHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.paragraphes = []
        self.courant = []
        self.ignores = []

    def couper(self):
        texte = " ".join(" ".join(self.courant).split())
        if texte:
            self.paragraphes.append(texte)
        self.courant.clear()

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "nav", "footer", "header", "noscript", "aside", "form"):
            self.ignores.append(tag)
        elif tag in ("p", "div", "h1", "h2", "h3", "li", "br", "tr") and not self.ignores:
            self.couper()

    def handle_endtag(self, tag):
        if tag in self.ignores:
            self.ignores.remove(tag)
        elif tag in ("p", "div", "h1", "h2", "h3", "li", "tr") and not self.ignores:
            self.couper()

    def handle_data(self, data):
        if not self.ignores:
            self.courant.append(data)


def mots(texte):
    return set(re.findall(r"\w{2,}", texte.casefold()))


def selectionner(paragraphes, question="", maximum=MAX_TEXTE):
    """Conserve les passages pertinents et leur ordre d'origine."""
    termes = mots(question)
    uniques = list(dict.fromkeys(" ".join(p.split()) for p in paragraphes if p.strip()))
    tries = sorted(enumerate(uniques), key=lambda x: -len(termes & mots(x[1])))
    choix, reste = {}, maximum
    for i, texte in tries:
        if reste < 1:
            break
        if choix and len(texte) > reste:
            continue
        choix[i] = texte[:reste]
        reste -= len(choix[i]) + 1
    return "\n".join(choix[i] for i in sorted(choix))


def texte_html(texte, question="", maximum=MAX_TEXTE):
    parseur = TexteHTML()
    parseur.feed(texte)
    parseur.close()
    parseur.couper()
    return selectionner(parseur.paragraphes, question, maximum)


def extrait(contenu, type_mime, question="", maximum=MAX_TEXTE):
    """Lit quelques pages de PDF textuel ou le texte HTML. Pas d'OCR."""
    if len(contenu) > MAX_OCTETS:
        raise ValueError("Document trop volumineux")
    if contenu.startswith(b"%PDF-"):
        from pypdf import PdfReader, apply_configuration

        with apply_configuration(maximum_declared_stream_length=MAX_OCTETS,
                                 zlib_maximum_output_length=4_000_000,
                                 stream_decoding_work_maximum_length=8_000_000,
                                 stream_parsing_work_maximum_count=100_000):
            pages = PdfReader(io.BytesIO(contenu)).pages
            return selectionner([ligne for p in pages[:4] for ligne in (p.extract_text() or "").splitlines()],
                                question, maximum)
    type_document = Message()
    type_document["content-type"] = type_mime
    try:
        texte = contenu.decode(type_document.get_content_charset() or "utf-8", errors="replace")
    except LookupError:
        texte = contenu.decode("utf-8", errors="replace")
    if type_mime.startswith(("text/html", "application/xhtml+xml")):
        return texte_html(texte, question, maximum)
    if type_mime.startswith("text/plain"):
        return selectionner(texte.splitlines(), question, maximum)
    return ""


def adresse_publique(hote):
    """Connexion à une adresse publique vérifiée, y compris après redirection."""
    adresses = socket.getaddrinfo(hote, 443, type=socket.SOCK_STREAM)
    for _, _, _, _, adresse in adresses:
        ip = ipaddress.ip_address(adresse[0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            raise ValueError("Adresse réseau non publique")
    if not adresses:
        raise ValueError("Adresse réseau introuvable")
    return adresses[0]


def telecharger(url, timeout=8):
    """HTTPS public uniquement ; limites d'octets, de durée et de redirections."""
    fin = time.monotonic() + timeout
    for _ in range(3):
        u = urlsplit(url)
        if u.scheme != "https" or not u.hostname or u.username or u.password or u.port not in (None, 443):
            raise ValueError("URL HTTPS publique attendue")
        famille, type_sock, protocole, _, adresse = adresse_publique(u.hostname)
        reste = fin - time.monotonic()
        if reste <= 0:
            raise TimeoutError("Délai de téléchargement dépassé")
        connexion = http.client.HTTPSConnection(u.hostname, timeout=reste)
        try:
            # Évite une seconde résolution DNS après validation, sans désactiver TLS.
            with socket.socket(famille, type_sock, protocole) as brut:
                brut.settimeout(reste)
                brut.connect(adresse)
                connexion.sock = ssl.create_default_context().wrap_socket(brut, server_hostname=u.hostname)
                cible = quote(u.path or "/", safe="/%:@!$&'()*+,;=")
                if u.query:
                    cible += "?" + quote(u.query, safe="=&?/:;+,%@!$'()*[]")
                connexion.request("GET", cible, headers={"User-Agent": "Mozilla/5.0 (rich-radar)", "Accept-Encoding": "identity"})
                with connexion.getresponse() as reponse:
                    if reponse.status in (301, 302, 303, 307, 308) and reponse.getheader("Location"):
                        url = urljoin(url, reponse.getheader("Location"))
                        continue
                    if reponse.status != 200:
                        raise OSError(f"HTTP {reponse.status}")
                    if reponse.getheader("Content-Encoding", "identity") != "identity":
                        raise ValueError("Encodage de document non pris en charge")
                    donnees = bytearray()
                    while len(donnees) <= MAX_OCTETS:
                        reste = fin - time.monotonic()
                        if reste <= 0:
                            raise TimeoutError("Lecture trop longue")
                        if connexion.sock:
                            connexion.sock.settimeout(reste)
                        bloc = reponse.read1(min(65536, MAX_OCTETS + 1 - len(donnees)))
                        if not bloc:
                            break
                        donnees.extend(bloc)
                    if len(donnees) > MAX_OCTETS:
                        raise ValueError("Document trop volumineux")
                    if reponse.length:
                        raise OSError("Document incomplet")
                    return bytes(donnees), reponse.getheader("Content-Type", "").lower()
        finally:
            connexion.close()
    raise ValueError("Trop de redirections")
