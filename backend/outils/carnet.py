"""Carnet des conseils en ajout seul (data/carnet.jsonl) et notation après coup à 7, 30 et 90 jours contre l'ETF Monde.

Bilan des réunions contre le tri automatique seul, qui achète toujours son premier candidat :
- mêmes séances que le titre retenu, rendements en EUR, et la même part de frais des deux côtés
  (2 € aller-retour sur le montant du conseil, sinon sur 150 €) ;
- « acheter » rapporte le titre retenu net de frais, « attendre » et « eviter » rapportent 0 ;
- par équipe, « oui » vaut acheter, « non » vaut 0, « absent » ne compte pas ;
- sous SEUIL cas, aucune conclusion ; au-delà, « indecis » tant que l'écart moyen ne dépasse pas deux erreurs types ;
- un cas sans cours pour l'un des deux titres ne compte pas, donc une faillite du premier du tri manque au bilan ;
- les lignes sans candidats (anciennes, ou titre demandé par son nom) sont exclues.
Règle d'un conseil : « attendre » est bon si le titre n'a pas battu l'ETF Monde de plus de 5 points.

Appelé en sous-processus par backend.reunion après un verdict, par backend.outils.moniteur ou en ligne de commande.
Ne modifie jamais un conseil passé et ne choisit aucun verdict."""
import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone
from statistics import stdev

import pandas as pd
import yfinance as yf

from backend.chemins import CARNET
from backend.outils import marche
from backend.regles import VOTANTS, jour_iso

MONDE = "IWDA.AS"
HORIZONS = (7, 30, 90)
VERDICTS = ("acheter", "attendre", "eviter")
FRAIS_AR_EUR = 2.0  # aller-retour, comme `backend.outils.marche mise` (--frais 1 par ordre)
SEUIL = 30  # cas en dessous desquels le bilan ne conclut rien
SEANCES = (5, 21)  # suite d'un événement daté


def snapshot(ticker):
    s = marche.snapshot(ticker)
    if not s.get("ok"):
        raise ValueError(f"{ticker} : {s.get('erreur', 'snapshot en échec')}")
    return s


def log(ticker, verdict, confiance, raison, montant=None, sortie=None, reunion=None):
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
    if reunion is not None:
        ligne.update(faits_de_reunion(reunion, ligne["ticker"], ligne["date"]))
    texte = json.dumps(ligne, ensure_ascii=False, allow_nan=False) + "\n"
    CARNET.parent.mkdir(exist_ok=True)
    with CARNET.open("a+b") as f:  # "a" : écrit toujours à la fin, n'écrase jamais
        if f.tell():
            f.seek(-1, 2)
            if f.read(1) != b"\n":  # ligne tronquée : ne pas coller la nouvelle dessus
                texte = "\n" + texte
        f.write(texte.encode("utf-8"))
    return {"ok": True, "conseil": ligne}


def faits_de_reunion(reunion, retenu, appris_le):
    """Ce que la réunion savait à ce moment-là. Rien n'est ajouté ici plus tard."""
    candidats, texte = reunion.get("candidats"), reunion.get("evenement")
    evenement = {"texte": texte, "type": reunion.get("evenement_type"), "date": jour_iso(reunion.get("evenement_date")),
                 "source": reunion.get("source"), "appris_le": appris_le} if texte else None
    return {"candidats": candidats, "essais": reunion.get("essais"), "premier": candidats[0]["ticker"] if candidats else None,
            "retenu": retenu, "votes": reunion.get("votes"), "evenement": evenement}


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


def suite(cours, change, evenement, aujourdhui=None):
    """Rendement EUR 5 et 21 séances après l'événement, ou après le jour où on l'a appris s'il était déjà passé."""
    aujourdhui = aujourdhui or datetime.now(cours.index.tz).date()
    appris = datetime.fromisoformat(evenement["appris_le"]).astimezone(cours.index.tz).date()
    depuis = max(date.fromisoformat(evenement["date"]), appris)
    seances = [d.date() for d in cours.index if depuis < d.date() < aujourdhui]
    return {str(n): arrondi(rendement(cours, change, seances[0], seances[n - 1], aujourdhui)) if len(seances) >= n else None
            for n in SEANCES}


def score():
    conseils, erreurs = lire_carnet()
    cache, debuts = {}, {}

    def besoins(c):
        """(change ou None, titre) ; GBp = pence : le facteur 1/100 s'annule dans un rendement."""
        devise = "GBP" if c["devise"] in ("GBp", "GBX") else c["devise"]
        return None if devise == "EUR" else f"{devise}EUR=X", str(c["ticker"])

    def premier(c):
        """(change ou None, titre) du premier candidat du tri, ou None si la ligne ne le dit pas."""
        try:
            x = c["candidats"][0]
            return besoins(x) if x["devise"] and x["ticker"] else None
        except (KeyError, IndexError, TypeError):
            return None

    for c in conseils:  # un seul téléchargement par symbole : depuis le conseil le plus ancien
        debut = datetime.fromisoformat(c["date"]).date() - timedelta(days=10)  # marge pour le taux de change
        for symbole in (*besoins(c), MONDE, *(premier(c) or ())):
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
        note = {k: c.get(k) for k in ("date", "ticker", "verdict", "confiance", "raison", "votes")}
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
            if (c.get("evenement") or {}).get("date"):
                note["suite_evenement"] = suite(titre, change, c["evenement"])
        except Exception as e:
            note["erreur"] = str(e)
            erreurs.append(f"{c['ticker']} ({c['date']}) : {e}")
        if "erreur" not in note and (tri := premier(c)):  # à part : sa panne n'efface pas la note du conseil
            try:
                part = FRAIS_AR_EUR / c["montant"] * 100 if c.get("montant") else marche.FRAIS_BACKTEST_AR_PCT
                autre = cours(tri[1])
                autre_change = None if tri[0] is None else cours(tri[0])
                contre = {}
                for j in HORIZONS:
                    f = fenetre(titre, le, j)
                    r, t = (rendement(titre, change, *f), rendement(autre, autre_change, *f)) if f else (None, None)
                    if r is not None and t is not None and not pd.isna(r) and not pd.isna(t):
                        contre[str(j)] = (r - part, t - part)
                note["contre_tri"] = contre
            except Exception as e:
                erreurs.append(f"premier du tri {tri[1]} ({c['date']}) : {e}")
    return {"ok": True, "conseils": notes, **resumer(notes), "bilan": comparer(notes), "sources_en_erreur": erreurs}


def arrondi(x):
    return None if x is None or pd.isna(x) else round(x, 2)


def comparer(notes):
    """Réunions, puis chaque équipe, contre le premier du tri seul (règle en tête de module)."""
    def bilan(achete):
        par_horizon = {}
        for j in map(str, HORIZONS):
            cas = []
            for n in notes:
                rendements, oui = n.get("contre_tri", {}).get(j), achete(n)
                if rendements and oui is not None:
                    cas.append((rendements[0] if oui else 0.0, rendements[1]))
            nb = len(cas)
            moyen = [sum(x) / nb for x in zip(*cas)] if cas else [None, None]
            ecart = moyen[0] - moyen[1] if cas else None
            bruit = 2 * stdev(a - b for a, b in cas) / nb ** .5 if nb >= SEUIL else 0
            par_horizon[j] = {
                "nb": nb, "reunion_moyen_pct": arrondi(moyen[0]), "tri_moyen_pct": arrondi(moyen[1]),
                "ecart_moyen_pct": arrondi(ecart),
                "conclusion": None if nb < SEUIL else "indecis" if abs(ecart) <= bruit else "reunions" if ecart > 0 else "tri"}
        return par_horizon

    def vote(equipe):
        return lambda n: {"oui": True, "non": False}.get(str(n["votes"].get(equipe))) \
            if isinstance(n.get("votes"), dict) else None

    return {"reunions": bilan(lambda n: n["verdict"] == "acheter"),
            "equipes": {e: bilan(vote(e)) for e in (*VOTANTS, "prevision")}}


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
            "avertissement": f"moins de {SEUIL} conseils : aucune conclusion" if echus < SEUIL else None}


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
        a_log.add_argument("--reunion", type=json.loads)
        sous.add_parser("score")
        a = vars(p.parse_args())
        sortie = log(**a) if a.pop("cmd") == "log" else score()
        print(json.dumps(sortie, ensure_ascii=False, allow_nan=False))
    except Exception as e:
        print(json.dumps({"ok": False, "erreur": str(e)}, ensure_ascii=False))
        sys.exit(1)


if __name__ == "__main__":
    main()
