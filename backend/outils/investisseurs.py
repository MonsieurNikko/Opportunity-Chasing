"""Achats récents d'actions par les dirigeants de leur entreprise."""
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path
from tempfile import NamedTemporaryFile

from backend.chemins import CACHE
from backend.outils.veille import borner_texte, classer, lire, transactions

URL_GROUPES = "http://openinsider.com/latest-cluster-buys"
COLONNES = ("X", "Filing Date", "Trade Date", "Ticker", "Company Name", "Industry", "Ins",
            "Trade Type", "Price", "Qty", "Owned", "ΔOwn", "Value", "1d", "1w", "1m", "6m")


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.table = self.row = self.cell = None
        self.lignes = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "table" and "tinytable" in attrs.get("class", "").split():
            self.table = True
        elif self.table and tag == "tr":
            self.row = []
        elif self.row is not None and tag in ("td", "th"):
            self.cell = {"texte": [], "ticker": []}
        elif self.cell is not None and tag == "a":
            href = attrs.get("href", "")
            if re.fullmatch(r"/[A-Za-z0-9.^=-]+", href):
                self.cell["ticker_actif"] = True

    def handle_data(self, data):
        if self.cell is not None:
            self.cell["texte"].append(data)
            if self.cell.get("ticker_actif"):
                self.cell["ticker"].append(data)

    def handle_endtag(self, tag):
        if self.cell is not None and tag == "a":
            self.cell["ticker_actif"] = False
        elif self.cell is not None and tag in ("td", "th"):
            text = borner_texte(" ".join(self.cell["texte"]))
            self.row.append(self.cell["ticker"] and borner_texte(" ".join(self.cell["ticker"])) or text)
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if len(self.row) == len(COLONNES):
                self.lignes.append(dict(zip(COLONNES, self.row)))
            self.row = None
        elif tag == "table" and self.table:
            self.table = None


def _date(x):
    return date.fromisoformat(x.strip()[:10])


def _entier(x):
    return int(re.sub(r"[^0-9]", "", x))


def lire_groupes(texte):
    page = _Page()
    page.feed(texte)
    sortie = []
    for r in page.lignes:
        try:
            ticker = r["Ticker"].strip().upper()
            entreprise, industrie = r["Company Name"], r["Industry"]
            if not ticker or r["Trade Type"].strip() != "P - Purchase":
                continue
            if "closed-end funds" in industrie.lower() or re.search(r"\b(fund|trust units|etf)\b", entreprise, re.I):
                continue
            sortie.append({"ticker": ticker, "entreprise": entreprise, "industrie": industrie,
                           "personnes": _entier(r["Ins"]), "montant_usd": _entier(r["Value"]),
                           "date_operation": _date(r["Trade Date"]).isoformat(),
                           "date_publique": _date(r["Filing Date"]).isoformat()})
        except (ValueError, KeyError, TypeError):
            continue
    return sortie


def confirmer(ligne):
    import yfinance as yf

    aujourd_hui = date.today()
    limite = aujourd_hui - timedelta(days=45)
    par_nom = {}
    for x in transactions(yf.Ticker(ligne["ticker"])):
        try:
            jour = date.fromisoformat(x["date"])
            montant = x["montant"]
            nom = (x.get("nom") or "").strip()
            if not nom or classer(x.get("texte")) != "achat_marche" or not (limite <= jour <= aujourd_hui) or montant is None:
                continue
            entree = par_nom.get(nom)
            if entree is None:
                par_nom[nom] = {"nom": nom, "poste": x.get("poste"), "montant_usd": int(montant), "date": x["date"]}
            else:
                entree["montant_usd"] += int(montant)
                entree["date"] = max(entree["date"], x["date"])
                if not entree["poste"] and x.get("poste"):
                    entree["poste"] = x["poste"]
        except (ValueError, TypeError):
            continue
    if len(par_nom) < 2:
        return None
    noms = sorted(par_nom.values(), key=lambda a: (-a["montant_usd"], a["nom"]))
    return {
        **ligne,
        "personnes": len(par_nom),
        "montant_usd": sum(a["montant_usd"] for a in noms),
        "date_operation": max(a["date"] for a in noms),
        "noms": noms[:5],
        "url": f"https://finance.yahoo.com/quote/{ligne['ticker']}/insider-transactions",
    }


def _lire_cache(fichier, aujourd_hui):
    try:
        cache = json.loads(Path(fichier).read_text(encoding="utf-8"))
        jour = date.fromisoformat(cache["date"])
        lignes = cache["lignes"]
        if isinstance(lignes, list) and lignes and 0 <= (aujourd_hui - jour).days <= 7:
            return lignes, jour.isoformat()
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return [], ""


def _ecrire_cache(fichier, aujourd_hui, lignes):
    chemin = Path(fichier)
    tmp_nom = None
    try:
        chemin.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile("w", dir=chemin.parent, encoding="utf-8", delete=False) as tmp:
            tmp_nom = tmp.name
            json.dump({"date": aujourd_hui.isoformat(), "lignes": lignes}, tmp, ensure_ascii=False)
        os.replace(tmp_nom, chemin)
    except OSError:
        if tmp_nom:
            try:
                os.unlink(tmp_nom)
            except OSError:
                pass


def collecter(maximum=15, duree=30, fichier=CACHE / "investisseurs.json"):
    fin = time.monotonic() + duree
    aujourd_hui = date.today()
    erreurs, pistes = [], []
    try:
        pistes = lire_groupes(lire(URL_GROUPES, timeout=min(20, duree)).decode("utf-8", errors="replace"))
    except Exception as e:
        lignes, date_liste = _lire_cache(fichier, aujourd_hui) if fichier else ([], "")
        return {"lignes": lignes[:maximum], "sources_en_erreur": [f"OpenInsider : {e}"], "date_liste": date_liste}
    limite = aujourd_hui - timedelta(days=21)
    pistes = [x for x in pistes if date.fromisoformat(x["date_publique"]) >= limite]
    pistes.sort(key=lambda x: (-x["personnes"], -x["montant_usd"], x["ticker"]))
    resultats = []
    reste = fin - time.monotonic()
    if pistes and reste > 0:
        pool = ThreadPoolExecutor(max_workers=6)
        futurs = {pool.submit(confirmer, x): x for x in pistes[:30]}
        try:
            for futur in as_completed(futurs, timeout=reste):
                try:
                    resultat = futur.result()
                    if resultat:
                        resultats.append(resultat)
                except Exception as e:
                    erreurs.append(f"Yahoo {futurs[futur]['ticker']} : {e}")
                if time.monotonic() >= fin:
                    break
        except TimeoutError:
            erreurs.append(f"Yahoo : durée de {duree} s dépassée")
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
    resultats.sort(key=lambda x: (-x["personnes"], -x["montant_usd"], x["ticker"]))
    lignes = resultats[:maximum]
    if lignes:
        if fichier:
            _ecrire_cache(fichier, aujourd_hui, lignes)
        return {"lignes": lignes, "sources_en_erreur": erreurs, "date_liste": aujourd_hui.isoformat()}
    if erreurs and fichier:
        lignes, date_liste = _lire_cache(fichier, aujourd_hui)
        return {"lignes": lignes[:maximum], "sources_en_erreur": erreurs, "date_liste": date_liste}
    return {"lignes": [], "sources_en_erreur": erreurs, "date_liste": ""}


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    resultat = collecter()
    for x in resultat["lignes"]:
        print(f"{x['ticker']} | {x['entreprise']} | {x['personnes']} personnes | {x['montant_usd']} USD")


if __name__ == "__main__":
    main()
