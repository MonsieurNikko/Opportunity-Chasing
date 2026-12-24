"""Lit et vérifie reglages.toml, le fichier de contrôle de l'utilisateur.

Appelé par backend.ia, backend.processus, backend.textes et backend.serveur. Relu à chaque réunion.
Ne contient aucune règle de vote : elles sont dans backend.regles et ne se règlent pas."""

from __future__ import annotations

from dataclasses import dataclass
import functools
import json
import os
from pathlib import Path
import re
import tomllib
from urllib.parse import urlsplit

from backend.chemins import FRONTEND, REGLAGES

# Radar lit des pages web non fiables : seulement une IA lancée sans accès aux fichiers.
# Le Boss n'a pas de fichier de consigne, dont agent-run a besoin.
PERMISES = {"decideur": ("qwen", "claude"), "veille": ("claude",),
            "quant": ("qwen", "claude", "antigravity", "codex", "copilot"), "controle": ("qwen", "claude", "antigravity", "codex", "copilot")}

# Proposées dans la page. Le fichier accepte aussi d'autres modèles.
PROPOSEES = ("qwen", "claude/haiku", "claude/sonnet", "claude/opus",
             "antigravity/gemini-4-hydrogen-medium", "antigravity/gemini-4-neon-medium",
             "antigravity/gemini-4-carbon-medium", "antigravity/gemini-4-carbon-high",
             "codex/gpt-6.2-sol-medium", "codex/gpt-6.3-astra-high")


DEVISES = ("EUR", "USD", "GBP", "CHF")
COMPTE = {"devise": "EUR", "courtier": "Trade Republic"}  # un reglages.toml sans [compte] vaut ceci


@dataclass(frozen=True)
class Equipe:
    ias: tuple[tuple[str, str], ...]  # (nom, modèle), dans l'ordre d'essai
    delai: int


@dataclass(frozen=True)
class Reglages:
    langue: str
    local: str
    delai_outils: int
    equipes: dict[str, Equipe]
    devise: str = COMPTE["devise"]
    courtier: str = COMPTE["courtier"]


def _table(d: dict, ou: str, cles: set[str]) -> dict:
    if not isinstance(d, dict):
        raise ValueError(f"reglages.toml : [{ou}] manque")
    if d.keys() != cles:
        fautes = [f"« {c} » est inconnu" for c in sorted(d.keys() - cles)] + [f"« {c} » manque" for c in sorted(cles - d.keys())]
        raise ValueError(f"reglages.toml, {ou} : {', '.join(fautes)}")
    return d


def _delai(v, ou: str) -> int:
    if type(v) is not int or not 10 <= v <= 1800:
        raise ValueError(f"reglages.toml, {ou}, delai : mets un nombre entier de secondes entre 10 et 1800")
    return v


def _ia(v, role: str, cle: str) -> tuple[str, str]:
    m = re.fullmatch(r"([a-z]+)(?:/([A-Za-z0-9][A-Za-z0-9._-]*))?", v) if isinstance(v, str) else None
    if not m or m[1] not in PERMISES[role]:
        raise ValueError(f"reglages.toml, equipes.{role}, {cle} : « {v} » n'est pas possible ici. Choix : {', '.join(PERMISES[role])}")
    if m[1] == "qwen" and m[2]:
        raise ValueError(f"reglages.toml, equipes.{role}, {cle} : écris « qwen » seul, le modèle se choisit au lancement de Strata")
    return m[1], m[2] or ""


def langues() -> list[str]:
    """Les langues proposées : les fichiers de frontend/langues."""
    return sorted(f.stem for f in (FRONTEND / "langues").glob("*.json") if re.fullmatch(r"[a-z]{2}", f.stem))


def _compte(v) -> dict:
    c = {**COMPTE, **v} if isinstance(v, dict) else v
    _table(c, "compte", set(COMPTE))
    if c["devise"] not in DEVISES:
        raise ValueError(f"reglages.toml, compte, devise : « {c['devise']} » n'est pas possible. Choix : {', '.join(DEVISES)}")
    nom = c["courtier"]
    # recopié dans le fichier et dans la page : ni guillemet, ni barre oblique inverse, ni retour à la ligne
    if not isinstance(nom, str) or len(nom) > 40 or not nom.isprintable() or set(nom) & set('"\\'):
        raise ValueError("reglages.toml, compte, courtier : 40 caractères au plus, sans guillemet")
    return c


def charger(chemin: Path = REGLAGES) -> Reglages:
    try:
        d = tomllib.loads(chemin.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise ValueError("Le fichier reglages.toml manque") from None
    except OSError as e:
        raise ValueError(f"reglages.toml ne peut pas être lu : {e.strerror}") from None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise ValueError(f"reglages.toml est mal écrit : {e}") from None
    compte = _compte(d.pop("compte", {}))
    _table(d, "début du fichier", {"langue", "local", "outils", "equipes"})
    # un fichier de langue absent ne bloque rien : backend.textes revient au français et le dit
    if not isinstance(d["langue"], str) or not re.fullmatch(r"[a-z]{2}", d["langue"]):
        raise ValueError(f"reglages.toml, langue : « {d['langue']} » doit être deux lettres, comme fr ou en")
    adresse = _table(d["local"], "local", {"adresse"})["adresse"]
    try:
        u = urlsplit(adresse)
        sur_ce_pc = u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost") and u.port and u.path in ("", "/") \
            and not (u.username or u.query or u.fragment)
    except (ValueError, AttributeError):
        sur_ce_pc = False
    if not sur_ce_pc:
        raise ValueError("reglages.toml, local, adresse : elle doit ressembler à http://127.0.0.1:8081 et rester sur ce PC")
    equipes = {}
    for role, e in _table(d["equipes"], "equipes", set(PERMISES)).items():
        _table(e, f"equipes.{role}", {"ia", "relais", "delai"})
        ias = [_ia(e["ia"], role, "ia")] + ([_ia(e["relais"], role, "relais")] if e["relais"] != "" else [])
        equipes[role] = Equipe(tuple(ias), _delai(e["delai"], f"equipes.{role}"))
    return Reglages(d["langue"], adresse.rstrip("/"), _delai(_table(d["outils"], "outils", {"delai"})["delai"], "outils"), equipes, **compte)


@functools.cache
def actuels() -> Reglages:
    """Une seule lecture par programme : une réunion garde les mêmes réglages du début à la fin."""
    return charger()


def choix(chemin: Path = REGLAGES) -> dict:
    """Ce que la page montre : l'IA et le remplaçant de chaque équipe, et ce qu'elle peut prendre."""
    r = {}
    for role, e in charger(chemin).equipes.items():
        ias = [f"{nom}/{modele}" if modele else nom for nom, modele in e.ias]
        permises = [x for x in PROPOSEES if x.split("/")[0] in PERMISES[role]]
        r[role] = {"ia": ias[0], "relais": ias[1] if len(ias) > 1 else "", "choix": permises + [x for x in ias if x not in permises]}
    return r


def _ecrire_valeur(lignes: list[str], section: str, cle: str, valeur: str) -> None:
    """Remplace la valeur de `cle` dans [section] ("" : avant la première table), sinon ajoute la ligne."""
    courante, fin = "", None
    for i, ligne in enumerate(lignes):
        if m := re.match(r"\s*\[([^\]]*)\]", ligne):
            courante = m[1].strip()
            fin = i + 1 if courante == section else fin
        elif courante == section and (m := re.match(rf"(\s*{cle}\s*=\s*)(\"(?:\\.|[^\"\\])*\"|'[^']*')", ligne)):
            lignes[i] = f"{m[1]}{json.dumps(valeur, ensure_ascii=False)}{ligne[m.end():]}"
            return
    saut = "\r\n" if lignes and lignes[0].endswith("\r\n") else "\n"
    if lignes and not lignes[-1].endswith("\n"):
        lignes[-1] += saut
    if fin is None:
        lignes += [saut, f"[{section}]{saut}"]
        fin = len(lignes)
    lignes.insert(fin, f"{cle} = {json.dumps(valeur, ensure_ascii=False)}{saut}")


def enregistrer(demande: dict, chemin: Path = REGLAGES) -> None:
    """Change seulement les lignes utiles. Le reste du fichier, commentaires compris, ne bouge pas.

    `demande` : {rôle: {ia, relais}} et, au choix, "langue" et "compte": {devise, courtier}."""
    avant = charger(chemin)  # un fichier déjà cassé se corrige à la main : on ne l'aggrave pas
    demande = dict(demande)
    langue = demande.pop("langue", avant.langue)
    compte = demande.pop("compte", {})
    if langue != avant.langue and langue not in langues():
        raise ValueError(f"reglages.toml, langue : « {langue} » n'existe pas dans frontend/langues")
    compte = _compte({"devise": avant.devise, "courtier": avant.courtier, **compte} if isinstance(compte, dict) else compte)
    _table(demande, "equipes", set(PERMISES))
    lignes, role = chemin.read_bytes().decode("utf-8").splitlines(keepends=True), None
    for r, e in demande.items():
        _table(e, f"equipes.{r}", {"ia", "relais"})
        _ia(e["ia"], r, "ia")
        if e["relais"] != "":
            _ia(e["relais"], r, "relais")
        if e["ia"] == e["relais"]:
            raise ValueError(f"reglages.toml, equipes.{r} : le remplaçant doit être une autre IA")
    for i, ligne in enumerate(lignes):
        if m := re.match(r"\s*\[(?:equipes\.(\w+))?", ligne):
            role = m[1]
        elif role and (m := re.match(r"(\s*(ia|relais)\s*=\s*)(\"[^\"]*\"|'[^']*')", ligne)):
            lignes[i] = f'{m[1]}"{demande[role][m[2]]}"{ligne[m.end():]}'
    if langue != avant.langue:
        _ecrire_valeur(lignes, "", "langue", langue)
    for cle, valeur in compte.items():
        if valeur != getattr(avant, cle):
            _ecrire_valeur(lignes, "compte", cle, valeur)
    essai = chemin.with_suffix(".essai")
    try:
        essai.write_bytes("".join(lignes).encode("utf-8"))
        apres = charger(essai)
        if {k: {"ia": v["ia"], "relais": v["relais"]} for k, v in choix(essai).items()} != demande \
                or (apres.langue, apres.devise, apres.courtier) != (langue, compte["devise"], compte["courtier"]):
            raise ValueError("reglages.toml est écrit d'une façon que la page ne sait pas modifier. Change-le à la main")
        os.replace(essai, chemin)
    finally:
        essai.unlink(missing_ok=True)
