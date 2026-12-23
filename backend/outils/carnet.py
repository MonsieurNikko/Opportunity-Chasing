"""Carnet des conseils en ajout seul (data/carnet.jsonl) et notation après coup à 7, 30 et 90 jours contre l'ETF Monde.

Appelé en sous-processus par backend.reunion après un verdict, par backend.outils.moniteur ou en ligne de commande.
Ne modifie jamais un conseil passé et ne choisit aucun verdict."""
import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import yfinance as yf

from backend.chemins import CARNET
from backend.outils import marche

MONDE = "IWDA.AS"
HORIZONS = (7, 30, 90)
VERDICTS = ("acheter", "attendre", "eviter")
FRAIS_AR_EUR = 2.0  # aller-retour, comme `backend.outils.marche mise` (--frais 1 par ordre)


def snapshot(ticker):
    s = marche.snapshot(ticker)
    if not s.get("ok"):
        raise ValueError(f"{ticker} : {s.get('erreur', 'snapshot en échec')}")
    return s


def log(ticker, verdict, confiance, raison, montant=None, sortie=None):
    if verdict not in VERDICTS:
        raise ValueError(f"verdict attendu : {', '.join(VERDICTS)}")
    if not 0 <= confiance <= 100:
        raise ValueError("confiance entre 0 et 100")
    if montant is not None and not 0 < montant < float("inf"):
        raise ValueError("montant strictement positif")
    s = snapshot(ticker)
    if verdict == "acheter" and s.get("perime") is not False:
        raise ValueError(f"achat refusé : prix périmé ({s.get('date_prix')})")
    if not s.get("devise"):
        raise ValueError(f"{ticker} : devise inconnue, conseil refusé")
    monde = snapshot(MONDE)
    ligne = {"date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "ticker": s.get("ticker") or ticker.upper(), "verdict": verdict, "confiance": confiance,
             "raison": raison, "montant": montant, "sortie": sortie,
             "prix": s["prix"], "devise": s["devise"], "date_prix": s.get("date_prix"),
             "monde_prix": monde["prix"]}
    texte = json.dumps(ligne, ensure_ascii=False, allow_nan=False) + "\n"
    CARNET.parent.mkdir(exist_ok=True)
    with CARNET.open("a+b") as f:  # "a" : écrit toujours à la fin, n'écrase jamais
        if f.tell():
            f.seek(-1, 2)
            if f.read(1) != b"\n":  # ligne tronquée : ne pas coller la nouvelle dessus
                texte = "\n" + texte
        f.write(texte.encode("utf-8"))
    return {"ok": True, "conseil": ligne}


def lire_carnet():
    """(conseils, erreurs). Une ligne illisible est signalée, jamais réécrite."""
    conseils, erreurs = [], []
    if not CARNET.exists():
        return conseils, erreurs
    for n, ligne in enumerate(CARNET.read_text(encoding="utf-8", errors="replace").split("\n"), 1):
        if not ligne.strip():
            continue
        try:
            c = json.loads(ligne)
            datetime.fromisoformat(c["date"]), c["ticker"], c["devise"]
            if c["verdict"] not in VERDICTS:
                raise ValueError("verdict inconnu")
            conseils.append(c)
        except (ValueError, KeyError, TypeError) as e:
            erreurs.append(f"carnet.jsonl ligne {n} illisible : {e}")
    return conseils, erreurs


def historique(symbole, debut):
    h = yf.Ticker(symbole).history(start=debut.isoformat(), auto_adjust=True, timeout=20)
    if h.empty:
        raise ValueError(f"aucun cours pour {symbole}")
    return h.dropna(subset=["Open", "Close"])


def taux_au(change, jour, avant=False):
    """Dernier taux connu ce jour-là ou avant ; avant=True : strictement avant (achat à l'ouverture)."""
    if change is None:
        return 1.0
    connus = change.loc[[d.date() < jour if avant else d.date() <= jour for d in change.index], "Close"]
    if connus.empty:
        raise ValueError(f"pas de taux de change au {jour}")
    return float(connus.iloc[-1])


def fenetre(cours, conseil_le, jours, aujourdhui=None):
    """(date d'entrée, date de sortie) des séances du titre, ou None si pas échu. Entrée : premier jour APRÈS
    le conseil (heure de la place) ; sortie : première séance terminée à partir de l'échéance."""
    if cours.empty:
        return None
    jour = conseil_le.astimezone(cours.index.tz).date()
    aujourdhui = aujourdhui or datetime.now(cours.index.tz).date()
    entrees = [d.date() for d in cours.index if d.date() > jour]
    sorties = [d for d in entrees if jour + timedelta(days=jours) <= d < aujourdhui]
    return (entrees[0], sorties[0]) if sorties else None


def rendement(cours, change, entree, sortie, aujourdhui=None):
    """Rendement EUR en % : ouverture de la 1re séance >= entree, clôture de la 1re séance terminée >= sortie.
    None si l'une manque."""
    if cours.empty:
        return None
    aujourdhui = aujourdhui or datetime.now(cours.index.tz).date()
    achats = cours[[d.date() >= entree for d in cours.index]]
    ventes = cours[[sortie <= d.date() < aujourdhui for d in cours.index]]
    if achats.empty or ventes.empty:
        return None
    achat = float(achats["Open"].iloc[0]) * taux_au(change, achats.index[0].date(), avant=True)
    vente = float(ventes["Close"].iloc[0]) * taux_au(change, ventes.index[0].date())
    return (vente / achat - 1) * 100


def juger(verdict, ecart):
    if ecart is None:
        return None
    return {"acheter": ecart > 0, "eviter": ecart < 0, "attendre": ecart <= 5}[verdict]


def score():
    conseils, erreurs = lire_carnet()
    cache, debuts = {}, {}

    def besoins(c):
        """(change ou None, titre) ; GBp = pence : le facteur 1/100 s'annule dans un rendement."""
        devise = "GBP" if c["devise"] in ("GBp", "GBX") else c["devise"]
        return None if devise == "EUR" else f"{devise}EUR=X", str(c["ticker"])

    for c in conseils:  # un seul téléchargement par symbole : depuis le conseil le plus ancien
        debut = datetime.fromisoformat(c["date"]).date() - timedelta(days=10)  # marge pour le taux de change
        for symbole in (*besoins(c), MONDE):
            debuts[symbole] = min(debut, debuts.get(symbole, debut))

    def cours(symbole):
        if symbole not in cache:
            try:
                cache[symbole] = historique(symbole, debuts[symbole])
            except Exception as e:
                cache[symbole] = e
        if isinstance(cache[symbole], Exception):
            raise cache[symbole]
        return cache[symbole]

    notes = []
    for c in conseils:
        note = {k: c.get(k) for k in ("date", "ticker", "verdict", "confiance", "raison")}
        notes.append(note)
        try:
            le = datetime.fromisoformat(c["date"])
            devise, ticker = besoins(c)
            change = None if devise is None else cours(devise)
            titre, monde = cours(ticker), cours(MONDE)
            frais_pct = None
            if c["verdict"] == "acheter":
                if c.get("montant"):
                    frais_pct = FRAIS_AR_EUR / c["montant"] * 100
                    note["frais"] = f"{FRAIS_AR_EUR:.0f} € aller-retour déduits du rendement net"
                else:
                    note["frais"] = "conseil sans montant : rendement brut, frais non déduits"
            horizons = {}
            for j in HORIZONS:
                f = fenetre(titre, le, j)  # le Monde est mesuré sur la même fenêtre que le titre
                r, m = (rendement(titre, change, *f), rendement(monde, None, *f)) if f else (None, None)
                net = None if r is None or frais_pct is None else r - frais_pct
                retenu = r if net is None else net  # l'écart et « bon » portent sur le net quand il existe
                ecart = None if retenu is None or m is None else retenu - m
                horizons[str(j)] = {"rendement_pct": arrondi(retenu), "rendement_brut_pct": arrondi(r),
                                    "rendement_net_pct": arrondi(net), "monde_pct": arrondi(m),
                                    "ecart_pct": arrondi(ecart), "bon": juger(c["verdict"], ecart)}
            note["horizons"] = horizons
        except Exception as e:
            note["erreur"] = str(e)
            erreurs.append(f"{c['ticker']} ({c['date']}) : {e}")
    return {"ok": True, "conseils": notes, **resumer(notes), "sources_en_erreur": erreurs}


def arrondi(x):
    return None if x is None or pd.isna(x) else round(x, 2)


def resumer(notes):
    resume = {}
    for v in VERDICTS:
        for j in map(str, HORIZONS):
            cas = [n["horizons"][j] for n in notes
                   if n["verdict"] == v and n.get("horizons", {}).get(j, {}).get("bon") is not None]
            resume.setdefault(v, {})[j] = {
                "nb": len(cas), "bons": sum(x["bon"] for x in cas),
                "ecart_moyen_pct": arrondi(sum(x["ecart_pct"] for x in cas) / len(cas)) if cas else None}
    echus = sum(any(h["bon"] is not None for h in n.get("horizons", {}).values()) for n in notes)
    return {"resume": resume, "conseils_echus": echus,
            "avertissement": "moins de 20 conseils : aucune conclusion" if echus < 20 else None}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        p = argparse.ArgumentParser(exit_on_error=False)
        sous = p.add_subparsers(dest="cmd", required=True)
        a_log = sous.add_parser("log", exit_on_error=False)
        a_log.add_argument("ticker")
        a_log.add_argument("verdict", choices=VERDICTS)
        a_log.add_argument("--confiance", type=int, required=True)
        a_log.add_argument("--raison", required=True)
        a_log.add_argument("--montant", type=float)
        a_log.add_argument("--sortie")
        sous.add_parser("score")
        a = vars(p.parse_args())
        sortie = log(**a) if a.pop("cmd") == "log" else score()
        print(json.dumps(sortie, ensure_ascii=False, allow_nan=False))
    except Exception as e:
        print(json.dumps({"ok": False, "erreur": str(e)}, ensure_ascii=False))
        sys.exit(1)


if __name__ == "__main__":
    main()
