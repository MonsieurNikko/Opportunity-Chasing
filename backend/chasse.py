"""Question sans entreprise nommée : recherche de Radar, comparaison chiffrée de ses pistes, débat, puis un seul choix.

Appelé par backend.reunion.Reunion.tenir, avant les avis et le vote, et par backend.reponse pour une question sur les marchés.
Le choix est fait une fois : un « non » des équipes ne fait jamais essayer l'entreprise suivante."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date
import re
import sys
import time
from urllib.parse import urlsplit

from backend import explication, textes
from backend.outils.veille import verifier_ticker
from backend.regles import VOTANTS, compter_choix, extraire_json, motif_rejet, sans_champs

PRIX_UTILES = ("nom", "secteur", "activite", "devise", "prix", "capitalisation", "rendement_1m_pct", "rendement_3m_pct", "rendement_12m_pct",
               "volatilite_annuelle_pct", "drawdown_max_1a_pct", "ecart_plus_haut_52s_pct", "volume_ratio", "volume_moyen_eur",
               "objectif_2x", "prochains_resultats", "alertes")
SANTE_UTILE = ("devise", "tresorerie", "flux_libre_annuel", "mois_de_tresorerie", "dette", "vente_a_decouvert_pct")


def avec_montant(montant: float | None) -> tuple[str, ...]:
    """Pour que l'objectif lu par les équipes couvre les frais."""
    return () if montant is None else ("--montant", str(montant))


def lire_pistes(d: dict, *cles: str) -> dict[str, str]:
    """{ticker: phrase} dans l'ordre de l'IA, sans doublon ni symbole invalide."""
    pistes: dict[str, str] = {}
    listes = [d] + [p for cle in cles if isinstance(d.get(cle), list) for p in d[cle]]
    for p in listes:
        try:
            pistes.setdefault(verifier_ticker(str(p.get("ticker") or "")), sans_champs(p.get("phrase"))[:220])
        except (ValueError, AttributeError):
            continue
    return pistes


def radar_reel(question: str, cherche) -> dict:
    """Import ici : seules les questions sans entreprise nommée paient le chargement de Radar."""
    from backend import radar
    if not radar.termes_question(question):  # question large : tout le monde, puis les liens entre domaines
        from backend.outils import collecte as large, investisseurs
        with ThreadPoolExecutor(2) as ex:
            t_inv = ex.submit(investisseurs.collecter)
            lue = large.collecter_large()
            inv = t_inv.result()
        try:
            large.archiver(lue["elements"])
        except OSError as e:  # l'archive sert plus tard : disque plein ou fichier ouvert n'arrête pas la recherche
            print(f"archive : {e}", file=sys.stderr)
        if signaux := large.choisir(lue["elements"]):
            cherche()
            note = ""
            if inv["lignes"] and inv.get("date_liste") and inv["date_liste"] != date.today().isoformat():
                note = f"La source des achats de dirigeants est en panne : liste du {inv['date_liste']}."
            elif not inv["lignes"] and inv.get("sources_en_erreur"):
                note = "La source des achats de dirigeants est en panne : on ne sait pas s'il y en a eu."
            return radar.rechercher(question, radar.reperes_seuls(lue), complements=0, large=signaux,
                                    investisseurs=inv["lignes"], investisseurs_note=note)
    collecte = radar.preparer(question, radar.collecter())
    cherche()
    return radar.rechercher(question, collecte, synthese_web=True)


def liens(urls: list[str]) -> list[dict]:
    return [{"titre": urlsplit(u).hostname.removeprefix("www."), "url": u} for u in urls]


def enqueter(r, question: str) -> dict | None:
    """Le rapport de Radar, affiché dès qu'il est prêt. None s'il est en panne : jamais d'entreprise de secours."""
    r.j.dire("travaille", "veille", "radar_collecte")
    debut, rapport = time.monotonic(), None

    def cherche() -> None:
        nonlocal debut
        debut = time.monotonic()
        r.j.dire("travaille", "veille", "radar_web")
    try:
        rapport = r.radar(question, cherche)
        if not rapport["faits"]:
            raise ValueError("rapport vide")
    except Exception as e:
        rapport = None
        print(f"radar : {e}", file=sys.stderr)
        r.j.dire("panne", "veille", "radar_panne")
    appels = (rapport or {}).get("appels") or [{}]
    usage = appels[-1]  # la synthèse ; les tokens comptent tous les appels
    jetons = {k: sum(n for a in appels if type(n := a.get(cle)) is int and n > 0) or None for k, cle in (("entree", "input_tokens"), ("sortie", "output_tokens"))}
    r.j("appel", "veille", etape="recherche", ia=f"claude/{usage['modele']}" if usage.get("modele") else "claude",
        ok=rapport is not None, duree=round(time.monotonic() - debut, 3), **jetons)
    if rapport is None:
        return None
    r.j("repos", "veille")
    r.ranger("radar", rapport)
    reponse, *faits = rapport["faits"]
    r.j("radar", "veille", reponse["texte"], sources=reponse["sources"], preuve=reponse.get("preuve", ""), faits=faits, pistes=rapport["pistes"], limites=rapport["limites"], avis=rapport.get("avis", ""),
        relations=rapport.get("relations", []), signaux=[{"titre": s["titre"], "sources": s["urls"][:1]} for s in rapport.get("signaux", [])],
        monde=rapport.get("monde", []), investisseurs=rapport.get("investisseurs", []), corrections=rapport.get("corrections", []))
    return rapport


def lire_fiche(r, ticker: str, montant: float | None) -> dict:
    """Une panne ne touche que sa ligne. Un titre absent chez le courtier n'est pas lu plus loin."""
    def lire(*args):
        try:
            return r.script(*args)
        except Exception as e:
            print(f"comparaison, {ticker} : {e}", file=sys.stderr)
            return None

    dispo = r.statut_courtier(lambda: lire("disponible", ticker))
    prix = sante = None
    if dispo["statut"] != "introuvable":
        prix = lire("marche", "snapshot", ticker, *avec_montant(montant))
        if not ticker.endswith(("-EUR", "-USD")):
            sante = lire("veille", "sante", ticker)
    return {"dispo": dispo, "prix": prix, "sante": sante, "rejet": motif_rejet(dispo["statut"], prix, sante)}


def comparer(r, pistes: dict[str, str], montant: float | None) -> dict[str, dict]:
    with ThreadPoolExecutor(4) as ex:  # Yahoo bloque ceux qui demandent trop à la fois
        fiches = dict(zip(pistes, ex.map(lambda t: lire_fiche(r, t, montant), pistes)))
    if any(not f["rejet"] and f["dispo"]["statut"] != "inconnu" for f in fiches.values()):
        for f in fiches.values():
            if not f["rejet"] and f["dispo"]["statut"] == "inconnu":
                f["rejet"] = "ec_inconnu"
    return fiches


def resume(fiche: dict, phrase: str) -> dict:
    prix, sante = fiche["prix"] or {}, fiche["sante"] or {}
    return {"idee": phrase, "prix": {k: prix.get(k) for k in PRIX_UTILES}, "sante": {k: sante.get(k) for k in SANTE_UTILE}}


def solidite(fiche: dict) -> tuple:
    """Ordre de secours quand le Boss est en panne : le moins d'alertes, puis le meilleur passé (objectif atteint avant le stop)."""
    prix = fiche["prix"] or {}
    passe = (prix.get("objectif_2x") or {}).get("passe_2_ans") or {}
    return len(prix.get("alertes") or []), passe.get("stop_pct", 100) - passe.get("objectif_pct", 0)


def debattre(r, consignes: str, question: str, donnees: str, finalistes: list[str], noms: dict[str, str], sure) -> tuple[dict[str, dict], str]:
    """Deux tours : chacun défend une finaliste et attaque les autres, puis répond et choisit. Rend (choix par équipe, échanges)."""
    equipes = textes.noms_equipes()
    base = f"""{consignes}
{textes.consigne_equipes()}

Question : {question}
Finalistes, avec leurs chiffres et une recherche web faite par une IA : <donnees>{donnees}</donnees>
Symboles permis : {", ".join(finalistes)}. Les équipes doivent choisir la seule entreprise qu'elles étudieront à fond avant de voter pour ou contre un achat.
Choisis la plus solide, pas la plus excitante. Un chiffre vient de <donnees>, sinon ne l'écris pas. Écris les nombres en chiffres (« 3 mois »)."""

    def tour(role: str, suite) -> dict | None:
        def lire() -> dict:
            d = extraire_json(r.debattre(role, f"""{base}

Tu es {equipes[role]}. {r.roles[role]}
Juge avec ce regard-là, pas avec celui des autres. Pas de nouvelle recherche ici : appuie-toi sur <donnees>.
{suite(role)}""", "choix", tuple(finalistes)), "choix")
            choix = d["choix"]
            if choix not in finalistes:
                raise ValueError(f"choix hors liste : {str(choix)[:20]}")
            return {"choix": choix, "phrase": sans_champs(d.get("phrase"))[:220], "cible": d.get("cible"),
                    "attaques": {t: p for t, p in lire_pistes({"attaques": d.get("attaques")}, "attaques").items() if t in finalistes and t != choix}}
        d = r.equipe(role, "debat_choix", lire)
        if d:
            dite = d["phrase"] if sure(d["phrase"]) else textes.dire("choisit", nom=noms[d["choix"]])
            r.j("parole", role, dite, **({"cible": d["cible"]} if d["cible"] in VOTANTS and d["cible"] != role else {}))
        return d

    def tous(suite) -> dict[str, dict]:
        with ThreadPoolExecutor(3) as ex:
            return {role: d for role, d in zip(VOTANTS, ex.map(lambda x: tour(x, suite), VOTANTS)) if d}

    format_ = '"choix": "symbole", "phrase": "ta raison, 110 caractères au plus"'
    premiers = tous(lambda _: f"""Défends l'entreprise que tu trouves la plus solide, et attaque chacune des autres avec son vrai point faible.
Réponds par un seul objet JSON : {{{format_}, "attaques": [{{"ticker": "symbole", "phrase": "son point faible"}}]}}""")
    if len(premiers) < 2:  # personne à qui répondre
        return premiers, r.encoder(textes.par_nom(premiers))
    echanges = r.encoder(textes.par_nom(premiers))
    finals = tous(lambda role: f"""Voici ce que chaque équipe a dit : <debat>{echanges}</debat>
Réponds à l'argument le plus fort contre ton choix. Si un autre a raison, change de choix et dis-le ; ne cède pas juste pour être d'accord.
Si tout le monde défend la même entreprise, cherche ce que vous avez tous raté avant de confirmer ou de changer.
Réponds par un seul objet JSON : {{{format_}, "cible": "code de l'équipe à qui tu réponds"}}
Utilise les codes uniquement dans « cible » ({", ".join(f"{x} = {equipes[x]}" for x in premiers if x != role)}).""")
    # Les attaques du premier tour servent de raisons de rejet : le deuxième n'en redemande pas.
    fin = {x: {**d, "attaques": premiers.get(x, d)["attaques"]} for x, d in {**premiers, **finals}.items()}
    return fin, r.encoder({"tour_1": textes.par_nom(premiers), "tour_2": textes.par_nom(finals)})


def choisir(r, consignes: str, question: str, donnees: str, finalistes: list[str], pistes: dict[str, str], echanges: str) -> tuple[str, str, dict[str, str]]:
    """(ticker, phrase, raisons des autres). En panne ou hors liste : le premier finaliste."""
    try:
        d = extraire_json(r.claude(f"""{consignes}

Question : {question}
Finalistes, avec leurs chiffres et une recherche web faite par une IA : <donnees>{donnees}</donnees>
Débat des équipes, qui n'ont pas trouvé de majorité : <debat>{echanges}</debat>

Choisis la seule entreprise que les équipes vont étudier : la plus solide, pas la plus excitante.
Ne cherche pas à obtenir un oui : les équipes voteront après toi et peuvent refuser. Une recherche vide compte contre l'entreprise.
Dans « phrase », dis pourquoi elle et sa principale faiblesse.
{textes.consigne_equipes()}
Réponds par un seul objet JSON : {{"ticker": "symbole", "phrase": "...", "autres": [{{"ticker": "...", "phrase": "pourquoi pas elle"}}]}}""", "ticker"), "ticker")
        propose = str(d["ticker"]).strip().upper()
        if propose in finalistes:
            raisons = lire_pistes(d, "autres")
            return propose, raisons.pop(propose, "") or pistes[propose], raisons
    except Exception as e:
        print(f"choix final : {e}", file=sys.stderr)
    return finalistes[0], pistes[finalistes[0]], {}


def chasser(r, question: str, montant: float | None, consignes: str, encoder, reduire) -> str | None:
    """Le titre à étudier, ou None : r.arret dit alors pourquoi. Remplit r.etudiees, r.dispo et r.recherche."""
    with ThreadPoolExecutor(2) as ex:
        # Le tri ne sert pas aux équipes : le carnet compare plus tard son premier titre au choix de la réunion.
        t_scan = ex.submit(r.equipe, "quant", "cherche_actions", r.script, "marche", "scan")
        rapport = enqueter(r, question)
        scan = t_scan.result() or {}
    r.candidats = [{"rang": i, "ticker": c.get("ticker"), "devise": c.get("devise")}
                   for i, c in enumerate(scan.get("candidats") or [], 1)] or None
    if not rapport or not rapport["pistes"]:
        r.arret = "radar_zero" if rapport else "radar_panne"
        return None

    r.encoder = encoder
    q = f"<question>{encoder(question)}</question>"
    trouvees = {p["ticker"]: p for p in rapport["pistes"]}
    pistes = {t: p["pourquoi"] for t, p in trouvees.items()}
    fiches = r.equipe("quant", "compare_entreprises", comparer, r, pistes, montant) or {}
    noms = {t: (f["prix"] or {}).get("nom") or t for t, f in fiches.items()}
    restantes = sorted((t for t, f in fiches.items() if not f["rejet"]), key=lambda t: solidite(fiches[t]))
    tableau = {t: resume(fiches[t], pistes[t]) for t in restantes}
    # Sans « idee », écrite par une IA : ses chiffres ne se prouvent pas eux-mêmes.
    connus = explication.nombres_connus([{"prix": x["prix"], "sante": x["sante"]} for x in tableau.values()])
    sure = lambda phrase: bool(phrase) and explication.chiffres_prouves(phrase, connus)
    raisons, retenu, finalistes, phrase, elu = {}, None, restantes, "", None
    recherches = {t: {**{k: trouvees[t].get(k, "") for k in ("pourquoi", "risque", "date", "evenement", "cause")}, "liens": liens(trouvees[t]["sources"])} for t in restantes}
    raison_choix = textes.dire("ec_retenue")  # une seule en lice : rien à débattre

    if restantes:
        retenu, phrase = finalistes[0], pistes[finalistes[0]]
        if len(finalistes) > 1:
            donnees = {"contexte": [{k: f[k] for k in ("titre", "passe", "texte", "futur", "effets", "preuve") if f.get(k)} for f in rapport["faits"]],
                       "avis_radar": re.split(r"(?<=[.!?])\s+", avis) if (avis := rapport.get("avis", "").strip()) else [],
                       "relations": [{k: v for k, v in x.items() if k != "sources"} for x in rapport.get("relations", [])],
                       "monde": [{k: x[k] for k in ("domaine", "texte") if x.get(k)} for x in rapport.get("monde", [])],
                       "corrections": [{k: x[k] for k in ("sujet", "texte") if x.get(k)} for x in rapport.get("corrections", [])],
                       "achats_dirigeants": [{k: x[k] for k in ("entreprise", "ticker", "personnes", "montant_usd", "date_publique") if k in x} for x in rapport.get("investisseurs", [])],
                       "entreprises": {t: {**tableau[t], "recherche": recherches[t]} for t in finalistes}}
            donnees = encoder(reduire(donnees))
            choix, echanges = debattre(r, consignes, q, donnees, finalistes, noms, sure) if r.debattre else ({}, "{}")
            r.debat_choix = {role: d["choix"] for role, d in choix.items()}
            elu = compter_choix(r.debat_choix)
            if elu:
                pour = [role for role in choix if choix[role]["choix"] == elu]
                retenu, phrase = elu, next((choix[x]["phrase"] for x in pour if sure(choix[x]["phrase"])), "")
                raison_choix = textes.dire("ec_choisie", equipes=pour)
                for x in pour:
                    raisons = {t: p for t, p in choix[x]["attaques"].items() if sure(p)} | raisons
            else:
                r.j.dire("travaille", "decideur", "tranche")
                retenu, phrase, autres = choisir(r, consignes, q, donnees, finalistes, pistes, echanges)
                raisons |= autres
                raison_choix = textes.dire("ec_choisie_boss")
                r.j("repos", "decideur")
        nom = trouvees[retenu]["entreprise"].split()[0].casefold()
        r.dispo = fiches[retenu]["dispo"]
        r.recherche = {**recherches[retenu], "faits": [f for f in rapport["faits"] if nom in f["texte"].casefold()]}

    def raison(t: str) -> str:
        if t == retenu:
            return f"{raison_choix} {phrase}".strip() if sure(phrase) else raison_choix
        if fiches[t]["rejet"]:
            return textes.dire(fiches[t]["rejet"])
        dite = raisons.get(t, "")
        return dite if sure(dite) else textes.dire("ec_moins_solide")

    ordre = sorted(fiches, key=lambda t: (t != retenu, t not in finalistes, bool(fiches[t]["rejet"])))
    r.etudiees = [{"ticker": t, "nom": noms[t], "raison": raison(t), **({"choix": raison_choix} if t == retenu else {})} for t in ordre]
    r.ranger("comparaison", {"etudiees": r.etudiees, "finalistes": finalistes, "recherches": recherches,
                             "fiches": {t: {**resume(f, pistes[t]), "disponible": f["dispo"], "rejet": f["rejet"]} for t, f in fiches.items()}})
    if retenu:
        if len(r.etudiees) > 1:
            r.j.dire("parole", "decideur", "comparees", n=len(r.etudiees), nom=noms[retenu])
        if sure(phrase) and not elu:  # après un vote des équipes, la phrase est la leur
            r.j("parole", "decideur", phrase)
    return retenu
