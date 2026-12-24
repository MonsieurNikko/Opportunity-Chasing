"""Règles pures de lecture des réponses JSON des IA et de calcul du verdict de réunion.

Appelé par backend.reunion, backend.processus, backend.ia et les tests.
Ne fait aucune entrée-sortie, aucun appel réseau et ne lit aucun fichier."""

from __future__ import annotations

from collections import Counter
from datetime import date
import json
import re
import sys
import unicodedata

VOTANTS = ("quant", "veille", "controle")
POSITIONS = ("acheter", "attendre", "eviter")
EVENEMENTS = ("essai", "autorisation", "resultats", "contrat", "geopolitique", "autre")

# Liste fixe des équipes appelées selon le type de question. « achat » est la réunion complète, avec vote.
EQUIPES_PAR_TYPE = {"achat": ("quant", "veille", "trading", "prevision", "controle"), "definition": (),
                    "marche": ("veille", "quant"), "montant": ("trading", "controle"), "hors_sujet": ()}
# Mots d'achat ou de vente, en français et en anglais, sans accents, avec les fautes courantes.
# Dans le doute, la réunion complète a lieu.
INTENTION = re.compile(r"\b((re)?buy(?! back)(s|ing)?|bought|(re)?sell(?! offs?\b(?! (my|all|the|some|these|everything)\b))(s|ing)?|sold|purchas(e[ds]?|ing)|"
                       r"hold(ing (on|my|it|them|onto))?|keep (my|it|them|holding)|bet(s|ting)?|"
                       r"worth (it|buying|investing|a (buy|look|shot))|good (buy|deal|investment|pick)|"
                       r"(where|what) (to|should i|can i) (put|park)|"
                       r"j?(r?achet\w*|achte\w*|aceht\w*|acheet\w*|ashet\w*|aheter|ajeter)|achats?|ventes? de (mes|ma|mon)|"
                       r"(invest(?!isseur|issements?\b|ors?\b|ments?\b)|ivest|invesi|invetis)\w*|(re)?v[ea]nd(s|re|ez|ons|u|us|ue|ues|rai|rais)?|"
                       r"bon(ne)? (investissement|affaire|plan)|garde[rsz]?|gardons|renforc\w*|(dans|ds) (quoi|koi)|op+ort\w*n\w*t\w*|pari(e|es|er|ez|ons)?|(?<!de )(?<!a )paris|"
                       r"(vaut|vau|vaux|vo) (il |t il )?(vraiment )?(le |la )?(cou|coup|cout|peine))\b")

# « Je mets 150 € sur Nvidia » demande un avis ; « combien je mets » demande un calcul.
ENGAGEMENT = re.compile(r"\b(je|j|on) (peux |veux |vais |dois )?(met[st]?|mettre|prend[s]?|prendre|place[r]?|mise[r]?|rentre[r]?)\b|"
                        r"\bi(( ?'| )?(m|ll))?( am| will| can| could| want to| wanna| going to)? "
                        r"(put(ting)?|plac(e|ing)|tak(e|ing)|stak(e|ing)|go(ing)? in)\b")
CALCUL = re.compile(r"\b(combien|quel(le)? (mise|somme|montant)|how much|(what|which) (stake|amount|sum))\b")


def simplifier(texte: str) -> str:
    """Minuscules sans accents ; « ’ » et les espaces spéciales deviennent des espaces, sans coller les mots."""
    return "".join(c if c.isascii() else " " for c in unicodedata.normalize("NFD", texte.lower()) if not unicodedata.combining(c))


def type_question(question: str, compris: dict) -> str:
    """Type final, d'après la question et la réponse de l'IA. Dans le doute : « achat »."""
    genre = compris.get("type")
    if not isinstance(genre, str) or genre not in EQUIPES_PAR_TYPE:
        return "achat"
    if genre == "hors_sujet":  # « acheter une voiture » reste hors sujet ; avec un titre, c'est un piège
        return "achat" if compris.get("ticker") else "hors_sujet"
    q = simplifier(question).replace("-", " ")
    return "achat" if INTENTION.search(q) or (ENGAGEMENT.search(q) and not CALCUL.search(q)) else genre


def extraire_json(texte: str, cle: str, *, unique: bool = False) -> dict:
    """Dernier objet avec la clé attendue. Pour un avis ou un vote, seul un doublon est admis."""
    trouve, i, lecteur = None, 0, json.JSONDecoder()
    while (i := texte.find("{", i)) >= 0:
        try:
            d, fin = lecteur.raw_decode(texte, i)
        except json.JSONDecodeError:
            i += 1
            continue
        if isinstance(d, dict) and cle in d:
            if unique and trouve is not None and d != trouve:
                trouve = None
                break
            trouve = d
        i = fin
    if trouve is None:
        raise RuntimeError("réponse illisible")
    return trouve


def jour_iso(x) -> str | None:
    """Une date AAAA-MM-JJ qui existe, sinon None : une date vague n'est jamais devinée."""
    try:
        return date.fromisoformat(x).isoformat() if re.fullmatch(r"\d{4}-\d\d-\d\d", x) else None
    except (TypeError, ValueError):
        return None


def sans_champs(x) -> str:
    """Retire les noms de champs du dossier (« objectif_2x ») d'une phrase d'IA, sans toucher aux adresses web."""
    def nettoyer(s: str) -> str:
        s = re.sub(r"\s?\(([a-z0-9_]+(?:(?:[,;] ?| et | and )[a-z0-9_]+)*)\)", lambda m: "" if "_" in m[1] else m[0], s)
        return re.sub(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b", lambda m: m[0].replace("_", " "), s)
    return "".join(p if p.startswith(("http://", "https://")) else nettoyer(p) for p in re.split(r"(https?://\S+)", str(x or "")))


def lire_avis(texte: str) -> dict:
    d = extraire_json(texte, "position", unique=True)
    confiance = d.get("confiance")
    if d["position"] not in POSITIONS or type(d.get("defaut_grave")) is not bool \
            or type(confiance) not in (int, float) or not 0 <= confiance <= 100:
        raise RuntimeError("avis mal formé")
    liens = [{"titre": str(x.get("titre", ""))[:120], "url": x["url"]} for x in d.get("liens") or []
             if isinstance(x, dict) and str(x.get("url", "")).startswith("https://")]
    return {"position": d["position"], "confiance": round(confiance), "phrase": sans_champs(d.get("phrase"))[:220],
            "arguments": [sans_champs(a)[:400] for a in (d.get("arguments") or [])[:5]], "change_avis": sans_champs(d.get("change_avis"))[:400],
            "evenement": sans_champs(d.get("evenement"))[:200], "evenement_date": jour_iso(d.get("evenement_date")),
            "evenement_type": d["evenement_type"] if d.get("evenement_type") in EVENEMENTS else None, "defaut_grave": d["defaut_grave"], "liens": liens[:6]}


def lire_vote(texte: str) -> dict:
    d = extraire_json(texte, "vote", unique=True)
    if d["vote"] not in ("oui", "non") or type(d.get("defaut_grave")) is not bool:
        raise RuntimeError("vote mal formé")
    vote = {"vote": d["vote"], "phrase": sans_champs(d.get("phrase"))[:220], "defaut_grave": d["defaut_grave"]}
    return {**vote, "cible": d["cible"]} if d.get("cible") in VOTANTS else vote


def compter_choix(choix: dict[str, str]) -> str | None:
    """L'entreprise choisie par au moins deux équipes sur trois, sinon None : le Boss tranche."""
    return next((t for t, voix in Counter(choix.values()).items() if voix >= 2), None)


def nombre_fini(x) -> bool:
    return type(x) in (int, float) and abs(x) <= sys.float_info.max


def prix_valide(prix: dict | None) -> bool:
    return (isinstance(prix, dict) and prix.get("ok", True) is True
            and nombre_fini(prix.get("prix")) and prix["prix"] > 0)


def motif_rejet(courtier: str, prix: dict | None, sante: dict | None) -> str | None:
    """Pourquoi une entreprise ne mérite pas d'être étudiée, ou None. Une donnée absente ne condamne pas, sauf le prix."""
    if courtier == "introuvable":
        return "ec_introuvable"
    if not prix_valide(prix):
        return "ec_prix"
    if prix.get("type") in ("ETF", "MUTUALFUND", "INDEX"):
        return "ec_fonds"
    if prix.get("perime") is not False:
        return "ec_perime"
    volume, mois = prix.get("volume_moyen_eur"), (sante or {}).get("mois_de_tresorerie")
    if nombre_fini(volume) and volume < 100_000:
        return "ec_peu_echange"
    if nombre_fini(mois) and mois < 6:
        return "ec_tresorerie"
    return None


def mise_valide(mise: dict | None, montant: float) -> bool:
    return (isinstance(mise, dict) and mise.get("ok", True) is True
            and ("prix" not in mise or prix_valide(mise))
            and all(nombre_fini(mise.get(k)) for k in ("mise_eur", "perte_max_eur", "stop_prix"))
            and 0 < mise["mise_eur"] <= montant and mise["perte_max_eur"] > 0 and mise["stop_prix"] >= 0)


def conclure(votes: dict[str, dict | None], perime: bool = False) -> str:
    """Un vote absent (None) bloque toujours l'achat."""
    v = {r: votes.get(r) for r in (*VOTANTS, "prevision")}
    grave = {r for r, x in v.items() if x and x["vote"] == "non" and x.get("defaut_grave")}
    if "controle" in grave and len(grave) >= 2:
        return "eviter"
    if not perime and all(v[r] and v[r]["vote"] == "oui" for r in VOTANTS) and not (v["prevision"] and v["prevision"]["vote"] == "non"):
        return "acheter"
    return "attendre"


def vote_prevision(d: dict) -> dict | None:
    """Oui à 55 % et plus, non à 45 % et moins. Modèles en désaccord : abstention."""
    sens = set()
    for m in d["modeles"].values():
        if m["peut_voter"]:
            p = m.get("probabilite_hausse_pct")
            if type(p) not in (int, float) or not 0 <= p <= 100:
                return None
            sens.add("oui" if p >= 55 else "non" if p <= 45 else None)
    return {"vote": sens.pop(), "phrase": "", "defaut_grave": False} \
        if len(sens) == 1 and None not in sens else None
