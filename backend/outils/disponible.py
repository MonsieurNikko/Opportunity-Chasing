"""Dit si un titre figure dans la liste publique des titres de Trade Republic.

Appelé en sous-processus par backend.reunion (`python -m backend.outils.disponible TICKER [--nom NOM]`).
Aucun compte, aucun identifiant, aucun ordre. Une absence de la liste n'est pas une preuve qu'on ne peut pas acheter."""
import argparse
from datetime import date
import io
import json
import re
import sys
import time
import unicodedata

from pypdf import PdfReader
import yfinance as yf

from backend.chemins import LISTE_TR
from backend.journal import ecrire
from backend.outils import veille

URL = "https://assets.traderepublic.com/assets/files/FR/Instrument_Universe_FR_fr.pdf"
MAX_OCTETS, MIN_TITRES, AGE_MAX = 10_000_000, 5000, 14  # octets, titres, jours
MAX_CANDIDATS, DUREE_MAX = 6, 30  # recherches Yahoo par titre, secondes
# mots qui ne distinguent pas une entreprise d'une autre
VIDES = frozenset("inc corp corporation company co ltd limited plc sa se ag nv the holdings holding group groupe spa "
                  "asa ab oyj as kgaa and adr ads class cl a b c technologies international incorporated "
                  "l la le koninklijke".split())


def lire_titres(texte):
    """[(isin, nom)] : chaque ligne utile de la liste vaut « ISIN Nom »."""
    return re.findall(r"^([A-Z]{2}[A-Z0-9]{9}\d) +(\S.*?)[ \t\r]*$", texte, re.M)


def extraire(pdf):
    return "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages)


def telecharger():
    pdf = veille.lire(URL, maxi=MAX_OCTETS)
    if not pdf.startswith(b"%PDF-"):
        raise ValueError("le fichier reçu n'est pas un PDF")
    titres = lire_titres(extraire(pdf))
    if len(titres) < MIN_TITRES:
        raise ValueError(f"liste trop courte : {len(titres)} titres")
    return titres


def liste():
    """(date de téléchargement, titres). Un téléchargement réussi par jour ; sinon l'ancienne, moins de 14 jours."""
    jour, ancienne, age = date.today(), None, None
    try:
        ancienne = json.loads(LISTE_TR.read_text(encoding="utf-8"))
        age = (jour - date.fromisoformat(ancienne["date"])).days
        ancienne["titres"] = [(str(i), str(n)) for i, n in ancienne["titres"]]
        if len(ancienne["titres"]) < MIN_TITRES:
            ancienne = None
    except (OSError, ValueError, KeyError, TypeError):
        ancienne = None
    if ancienne and age == 0:
        return ancienne["date"], ancienne["titres"]
    try:
        titres = telecharger()
    except Exception as e:
        if ancienne and 0 <= age < AGE_MAX:
            print(f"liste de Trade Republic non rafraîchie : {e}", file=sys.stderr)
            return ancienne["date"], ancienne["titres"]
        raise
    try:
        LISTE_TR.parent.mkdir(parents=True, exist_ok=True)
        ecrire(LISTE_TR, json.dumps({"date": str(jour), "titres": titres}, ensure_ascii=False))
    except OSError as e:  # la liste lue sert quand même
        print(f"liste de Trade Republic non enregistrée : {e}", file=sys.stderr)
    return str(jour), titres


def sans_accents(nom):
    return "".join(c for c in unicodedata.normalize("NFD", nom) if not unicodedata.combining(c))


def normaliser(nom):
    """Nom comparable : sans accents, sans « (A) » ou « (ADR) » final, sans formes juridiques."""
    return veille.normaliser(re.sub(r"(\s*\([^)]*\))+\s*$", "", sans_accents(nom)).replace("/", ""))  # « A/S » vaut « AS »


def mots(nom):
    return [m for m in re.findall(r"[a-z0-9]+", sans_accents(nom).lower()) if m not in VIDES]


def chercher(ticker, nom, titres):
    """(isin, nom) du titre reconnu, ou None. Lève une exception si on ne peut pas conclure."""
    cible = normaliser(nom)
    if cible:
        memes = [t for t in titres if normaliser(t[1]) == cible]
        if memes:
            return min(memes, key=lambda t: "(" in t[1])  # « NVIDIA » avant « NVIDIA (CDR) »
    voulus = mots(nom)
    if not voulus:
        raise ValueError(f"nom trop vague : {nom!r}")
    proches = [(isin, n, mots(n)) for isin, n in titres]
    sigle = "".join(m[0] for m in re.findall(r"[a-z0-9]+", sans_accents(nom).lower()))  # la liste dit « TSMC », « IBM », « BMW »
    est_sigle = lambda m: bool(m) and min(len(m[0]), len(sigle)) > 2 and abs(len(m[0]) - len(sigle)) < 2 and (sigle.startswith(m[0]) or m[0].startswith(sigle))
    proches = sorted((p for p in proches if p[2][:1] == voulus[:1] or est_sigle(p[2])),
                     key=lambda p: (not est_sigle(p[2]), -len(set(p[2]) & set(voulus)), len(set(p[2]) - set(voulus))))
    fin, panne = time.monotonic() + DUREE_MAX, None

    def yahoo(requete):
        reste = fin - time.monotonic()
        if reste <= 0:
            raise TimeoutError(f"recherche de plus de {DUREE_MAX} s")
        return yf.Search(requete, max_results=8, news_count=0, timeout=min(10, reste)).quotes

    for isin, n, m in proches[:MAX_CANDIDATS]:
        try:
            symboles = [q.get("symbol") for q in yahoo(isin)]
            if ticker in symboles:
                return isin, n
            if not symboles and est_sigle(m):  # Yahoo ne connaît pas l'ISIN de TSMC : son sigle doit mener au même nom complet
                # sigle seul : « TSMC Materials » ou « TSMC Holdings » serait une autre société
                if cible and normaliser(n) == m[0] and any(normaliser(q.get("longname") or "") == cible for q in yahoo(m[0])):
                    return isin, n
                panne = ValueError(f"{n} ressemble au titre, mais Yahoo ne le confirme pas")
        except Exception as e:
            panne = e
    if panne:
        raise panne
    return None


def verifier(ticker, nom=None):
    ticker = veille.verifier_ticker(ticker)
    r = {"ok": True, "statut": "inconnu", "ticker": ticker, "nom": None, "isin": None, "date": None, "url": URL}
    if re.fullmatch(r"\w+-(USD|EUR)", ticker):
        return {**r, "erreur": "les cryptos ne sont pas dans cette liste"}
    try:
        jour, titres = liste()
        r["date"] = jour
        nom = nom or veille.nom_entreprise(ticker)
        if not nom:
            raise ValueError("nom de l'entreprise introuvable")
        trouve = chercher(ticker, nom, titres)
    except Exception as e:  # liste ou recherche en panne : on ne sait pas
        return {**r, "erreur": str(e)[:200]}
    if not trouve:
        return {**r, "statut": "introuvable"}
    return {**r, "statut": "oui", "isin": trouve[0], "nom": trouve[1]}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        p = argparse.ArgumentParser(exit_on_error=False)
        p.add_argument("ticker")
        p.add_argument("--nom")
        a = p.parse_args()
        print(json.dumps(verifier(a.ticker, a.nom), ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"ok": False, "erreur": str(e)}, ensure_ascii=False))
        sys.exit(1)


if __name__ == "__main__":
    main()
