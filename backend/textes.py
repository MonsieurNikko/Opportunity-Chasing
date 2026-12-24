"""Phrases fixes du programme, lues dans frontend/langues/<langue>.json, le même fichier que la page.

Appelé par backend.journal, backend.reunion, backend.reponse, backend.explication et backend.serveur.
Ne traduit pas ce que disent les IA : il leur demande seulement d'écrire dans la langue choisie."""

from __future__ import annotations

import functools
import json
import re
import string

from backend import reglages
from backend.chemins import FRONTEND

DEFAUT = "fr"
CONSIGNE_MONDE = ("Ne parle d'un événement de « monde » que si tu peux expliquer son lien direct avec "
                  "l'entreprise. Dans ce cas, explique ce lien.")
SYMBOLES = {"EUR": "€", "USD": "$", "GBP": "£", "CHF": "CHF"}


def _lire(code: str) -> dict:
    return json.loads((FRONTEND / "langues" / f"{code}.json").read_text(encoding="utf-8-sig"))


def champs(texte: str) -> set[str]:
    """Nom et format : « {n:d} » ferait échouer un montant à virgule."""
    return {f"{c}:{f}{conv or ''}" for _, c, f, conv in string.Formatter().parse(texte) if c is not None}


def defauts(d, ref, ou: str = "") -> list[str]:
    """Clés manquantes, en trop, vides ou aux paramètres {…} différents de ceux de `ref`."""
    if isinstance(ref, dict):
        if not isinstance(d, dict):
            return [f"{ou} : table attendue"]
        r = [f"{ou}{k} : manque" for k in ref if k not in d] + [f"{ou}{k} : en trop" for k in d if k not in ref]
        return r + [x for k in ref if k in d for x in defauts(d[k], ref[k], f"{ou}{k}.")]
    if not isinstance(d, str) or not d.strip():
        return [f"{ou} : vide"]
    try:
        return [] if champs(d) == champs(ref) else [f"{ou} : paramètres différents"]
    except ValueError:
        return [f"{ou} : accolade mal fermée"]


@functools.cache
def _verifiee(code: str) -> dict:  # une exception n'est pas gardée : un fichier réparé est relu
    d = _lire(code)
    if code != DEFAUT and (problemes := defauts(d, _lire(DEFAUT))):
        raise ValueError(f"langue {code} : {problemes[0]}")
    return d


def langue(code: str) -> dict:
    """Le français si le fichier manque ou est abîmé."""
    try:
        return _verifiee(code)
    except (OSError, ValueError):
        return _verifiee(DEFAUT)


def nom_langue(code: str) -> str:
    """Un fichier abîmé garde son code."""
    try:
        return _verifiee(code)["nom"]
    except (OSError, ValueError):
        return code


def reglage(nom: str):
    """La valeur de reglages.toml, ou celle par défaut s'il est invalide : l'erreur doit pouvoir s'afficher."""
    try:
        return getattr(reglages.actuels(), nom)
    except ValueError:
        return {"langue": DEFAUT, **reglages.COMPTE}[nom]


def langue_choisie(relire: bool = False) -> str:
    """La langue vraiment utilisée."""
    if relire:
        reglages.actuels.cache_clear()
        _verifiee.cache_clear()
    code = reglage("langue")
    try:
        _verifiee(code)
    except (OSError, ValueError):
        return DEFAUT
    return code


def langue_abimee() -> str:
    """La langue demandée mais inutilisable, sinon ""."""
    code = reglage("langue")
    return "" if code == langue_choisie() else code


def nombre(x: float) -> str:
    return f"{x:.{2 if x >= 1 else 4}f}".rstrip("0").rstrip(".").replace(".", langue(langue_choisie())["page"]["decimale"])


def argent(x: float, devise: str = "") -> str:
    """Un montant avec sa devise, placée selon la langue. Sans devise : celle du compte."""
    devise = devise or reglage("devise")
    if devise == "GBp":  # Londres cote en pence
        x, devise = x / 100, "GBP"
    symbole = SYMBOLES.get(devise, devise)
    modele = langue(langue_choisie())["page"]["format_argent"]
    if len(symbole) > 1 and "{symbole}{n}" in modele:  # « CHF 90 », pas « CHF90 »
        symbole += "\u00a0"
    return modele.format(n=nombre(x), symbole=symbole)


def noms_equipes() -> dict:
    return {cle: equipe["nom"] for cle, equipe in langue(langue_choisie())["equipes"].items()}


def par_nom(avis: dict) -> dict:
    noms = noms_equipes()
    return {noms.get(cle, cle): valeur for cle, valeur in avis.items() if valeur}


def consigne_langue() -> str:
    nom = langue(langue_choisie())["nom"]
    return (f"Écris tous les textes destinés à l'utilisateur (phrase, arguments, risque, événement, explication) en "
            f"« {nom} », avec des mots simples. Les clés JSON et les codes (acheter, attendre, eviter, oui, non, "
            f"types de question) ne changent jamais.")


def consigne_equipes() -> str:
    """Ce que reçoit toute IA dont le texte sera lu par l'utilisateur."""
    return "Pour désigner les équipes, utilise uniquement ces noms : " + ", ".join(noms_equipes().values()) + ". " + consigne_langue()


def consigne_devise() -> str:
    devise = reglage("devise")
    if devise == "EUR":
        return ""
    return (f"La devise du compte est {devise} : « montant_eur », « mise_eur », « frais_aller_retour_eur », « perte_*_eur » "
            f"et le signe € à propos de la mise, des frais ou de la perte sont en {devise}. Les prix restent dans la devise "
            f"du titre ; « prix_eur » et « volume_moyen_eur » sont bien en euros.")


def dire(code: str, **params) -> str:
    d = langue(langue_choisie())
    if "equipes" in params:  # des identifiants : on affiche les noms
        params["equipes"] = ", ".join(d["equipes"][e]["nom"] for e in params["equipes"])
    for cle in ("mise", "perte", "montant"):  # des nombres : on ajoute la devise du compte
        if cle in params:
            params[cle] = argent(float(params[cle]))
    return re.sub(r"(?<!\.)\.\.(?!\.)", ".", d["journal"][code].format(**params))  # « Apple Inc.. »
