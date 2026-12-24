"""Question sans entreprise nommée : liste large, comparaison chiffrée, recherche web sur les meilleures, puis un seul choix.

Appelé par backend.reunion.Reunion.tenir, avant les avis et le vote.
Le choix est fait une fois : un « non » des équipes ne fait jamais essayer l'entreprise suivante."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import sys

from backend import explication, textes
from backend.outils.veille import verifier_ticker
from backend.regles import VOTANTS, compter_choix, extraire_json, motif_rejet, sans_champs

# Le Boss décide des nombres. Ces plafonds évitent seulement qu'une réponse folle lance des centaines de programmes.
MAX_PISTES, MAX_CREUSEES = 20, 6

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


def lister(r, consignes: str, question: str, trouve: dict) -> dict[str, str]:
    r.j.dire("travaille", "decideur", "choisit_piste")
    d = extraire_json(r.chercheur("decideur", f"""{consignes}

Question : {question}
Trouvailles des scripts : <donnees>{trouve}</donnees>

Dresse la liste large des entreprises cotées à comparer avant de choisir. Décide toi-même combien : assez pour ne pas rater
une meilleure idée, {MAX_PISTES} au plus.
- Si la question nomme un secteur, un pays ou un thème, prends uniquement des entreprises qui en font vraiment partie,
  avec tous ses principaux acteurs, même absents de ces données. Prends le mot au sens courant : ni leurs fournisseurs, ni des
  entreprises voisines (« big tech » veut dire Apple, Microsoft, Alphabet, Amazon, Meta et leurs semblables, pas les fabricants de puces).
- Sinon, choisis des entreprises citées dans ces données ou directement exposées à un événement de « monde », même si elles
  n'y sont pas citées. Dans ce dernier cas, explique le lien dans « phrase » pour chaque piste concernée.
Vérifie sur le web, si tu y as accès, ce qui est récent. Ne garde pas une entreprise seulement parce qu'elle est connue ou qu'on en parle beaucoup.
{textes.consigne_equipes()}
Réponds par un seul objet JSON : {{"ticker": "symbole Yahoo", "phrase": "pourquoi la regarder", "autres": [{{"ticker": "...", "phrase": "..."}}]}}""", "ticker"), "ticker")
    r.j("repos", "decideur")
    pistes = lire_pistes(d, "autres")
    if not pistes:
        raise ValueError(f"ticker invalide : {d['ticker']!r}")
    return dict(list(pistes.items())[:MAX_PISTES])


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


def preselection(r, consignes: str, question: str, tableau: str, restantes: list[str]) -> tuple[list[str], dict[str, str]]:
    """(titres à creuser, raisons des autres). En panne : les premiers de la liste."""
    try:
        d = extraire_json(r.claude(f"""{consignes}

Question : {question}
Entreprises comparées, avec leurs chiffres : <donnees>{tableau}</donnees>

Choisis celles qui méritent une vraie recherche web avant de décider. Décide toi-même combien, {MAX_CREUSEES} au plus.
Sois sévère : on parle d'argent réel. Regarde la santé financière, les alertes, ce que le titre a déjà fait et le prochain événement daté.
Une baisse récente n'est pas une bonne affaire à elle seule.
{textes.consigne_equipes()}
Réponds par un seul objet JSON : {{"pistes": ["symbole", "..."], "ecartees": [{{"ticker": "...", "phrase": "pourquoi pas elle"}}]}}""", "pistes"), "pistes")
        choix = [t for t in dict.fromkeys(str(t).strip().upper() for t in d["pistes"]) if t in restantes]
        raisons = lire_pistes(d, "ecartees")
    except Exception as e:
        print(f"présélection : {e}", file=sys.stderr)
        choix, raisons = [], {}
    return (choix or restantes)[:MAX_CREUSEES], raisons


def creuser(r, consignes: str, ticker: str, fiche: str) -> dict | None:
    try:
        d = extraire_json(r.chercheur("veille", f"""{consignes}

Tu prépares le choix d'une entreprise à étudier. Fais une vraie recherche web sur {ticker} seulement.
Ses chiffres : <donnees>{fiche}</donnees>
Trouve : le prochain événement daté, ce que le marché sait déjà, le plus gros risque, et le meilleur argument de ceux qui n'y croient pas.
Préfère les documents officiels et les articles récents. Un fait sans adresse web ne compte pas. Si tu ne trouves rien de solide, dis-le.
Réponds par un seul objet JSON : {{"evenement": "événement et date, ou vide", "deja_connu": "...", "risque": "...", "contre": "...",
"liens": [{{"titre": "...", "url": "https://..."}}]}}""", "evenement"), "evenement")
    except Exception as e:
        print(f"recherche, {ticker} : {e}", file=sys.stderr)
        return None
    liens = d.get("liens") if isinstance(d.get("liens"), list) else []
    return {**{k: str(d.get(k) or "")[:300] for k in ("evenement", "deja_connu", "risque", "contre")},
            "liens": [{"titre": str(x.get("titre", ""))[:120], "url": x["url"]} for x in liens
                      if isinstance(x, dict) and str(x.get("url", "")).startswith("https://")][:6]}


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
    """Le titre à étudier, ou None si aucun ne passe les contrôles. Remplit r.etudiees, r.dispo et r.recherche."""
    with ThreadPoolExecutor(3) as ex:
        taches = {"scan": ex.submit(r.equipe, "quant", "cherche_actions", r.script, "marche", "scan"),
                  "news": ex.submit(r.equipe, "veille", "lit_news_monde", r.script, "veille", "news"),
                  "essais": ex.submit(r.equipe, "controle", "lit_essais", r.script, "veille", "essais")}
        trouve = {k: t.result() for k, t in taches.items()}
    if not any(trouve.values()):
        raise RuntimeError(textes.dire("aucune_source"))
    r.ranger("chasse", trouve)
    r.candidats = [{"rang": i, "ticker": c.get("ticker"), "devise": c.get("devise")}
                   for i, c in enumerate((trouve["scan"] or {}).get("candidats") or [], 1)]
    r.essais = sorted({e["ticker"] for e in (trouve["essais"] or {}).get("essais") or [] if e.get("ticker")})

    r.encoder = encoder
    q = f"<question>{encoder(question)}</question>"
    pistes = lister(r, consignes, q, encoder(reduire(trouve)))
    fiches = r.equipe("quant", "compare_entreprises", comparer, r, pistes, montant) or {}
    noms = {t: (f["prix"] or {}).get("nom") or t for t, f in fiches.items()}
    restantes = sorted((t for t, f in fiches.items() if not f["rejet"]), key=lambda t: solidite(fiches[t]))
    tableau = {t: resume(fiches[t], pistes[t]) for t in restantes}
    # Sans « idee », écrite par une IA : ses chiffres ne se prouvent pas eux-mêmes.
    connus = explication.nombres_connus([{"prix": x["prix"], "sante": x["sante"]} for x in tableau.values()])
    sure = lambda phrase: bool(phrase) and explication.chiffres_prouves(phrase, connus)
    raisons, retenu, creusees, finalistes, phrase, elu = {}, None, {}, [], "", None
    raison_choix = textes.dire("ec_retenue")  # une seule en lice : rien à débattre

    if restantes:
        r.j.dire("travaille", "decideur", "compare_chiffres")
        finalistes, raisons = preselection(r, consignes, q, encoder(reduire(tableau)), restantes) if len(restantes) > 1 else (restantes, {})
        r.j("repos", "decideur")
        with ThreadPoolExecutor(3) as ex:
            creusees = r.equipe("veille", "creuse_finalistes", lambda: dict(zip(finalistes, ex.map(
                lambda t: creuser(r, consignes, t, encoder(reduire(tableau[t]))), finalistes)))) or {}
        retenu, phrase = finalistes[0], pistes[finalistes[0]]
        if len(finalistes) > 1:
            donnees = {t: {**tableau[t], "recherche": creusees.get(t)} for t in finalistes}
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
        r.dispo, r.recherche = fiches[retenu]["dispo"], creusees.get(retenu)

    def raison(t: str) -> str:
        if t == retenu:
            return f"{raison_choix} {phrase}".strip() if sure(phrase) else raison_choix
        if fiches[t]["rejet"]:
            return textes.dire(fiches[t]["rejet"])
        dite = raisons.get(t, "")
        return dite if sure(dite) else textes.dire("ec_moins_solide")

    ordre = sorted(fiches, key=lambda t: (t != retenu, t not in finalistes, bool(fiches[t]["rejet"])))
    r.etudiees = [{"ticker": t, "nom": noms[t], "raison": raison(t), **({"choix": raison_choix} if t == retenu else {})} for t in ordre]
    r.ranger("comparaison", {"etudiees": r.etudiees, "finalistes": finalistes, "recherches": creusees,
                             "fiches": {t: {**resume(f, pistes[t]), "disponible": f["dispo"], "rejet": f["rejet"]} for t, f in fiches.items()}})
    if retenu:
        if len(r.etudiees) > 1:
            r.j.dire("parole", "decideur", "comparees", n=len(r.etudiees), nom=noms[retenu])
        if sure(phrase) and not elu:  # après un vote des équipes, la phrase est la leur
            r.j("parole", "decideur", phrase)
    return retenu
