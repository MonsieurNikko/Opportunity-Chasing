"""Lit et vérifie reglages.toml, le fichier de contrôle de l'utilisateur.

Appelé par backend.ia, backend.processus, backend.textes et backend.serveur. Relu à chaque réunion.
Ne contient aucune règle de vote : elles sont dans backend.regles et ne se règlent pas."""

from __future__ import annotations

from dataclasses import dataclass
import functools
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


def charger(chemin: Path = REGLAGES) -> Reglages:
    try:
        d = tomllib.loads(chemin.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise ValueError("Le fichier reglages.toml manque") from None
    except OSError as e:
        raise ValueError(f"reglages.toml ne peut pas être lu : {e.strerror}") from None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise ValueError(f"reglages.toml est mal écrit : {e}") from None
    _table(d, "début du fichier", {"langue", "local", "outils", "equipes"})
    if not isinstance(d["langue"], str) or not re.fullmatch(r"[a-z]{2}", d["langue"]) or not (FRONTEND / "langues" / f"{d['langue']}.json").exists():
        raise ValueError(f"reglages.toml, langue : « {d['langue']} » n'existe pas dans frontend/langues")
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
    return Reglages(d["langue"], adresse.rstrip("/"), _delai(_table(d["outils"], "outils", {"delai"})["delai"], "outils"), equipes)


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


def enregistrer(demande: dict, chemin: Path = REGLAGES) -> None:
    """Change seulement les lignes « ia » et « relais ». Le reste du fichier, commentaires compris, ne bouge pas."""
    charger(chemin)  # un fichier déjà cassé se corrige à la main : on ne l'aggrave pas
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
    essai = chemin.with_suffix(".essai")
    try:
        essai.write_bytes("".join(lignes).encode("utf-8"))
        if {k: {"ia": v["ia"], "relais": v["relais"]} for k, v in choix(essai).items()} != demande:
            raise ValueError("reglages.toml est écrit d'une façon que la page ne sait pas modifier. Change-le à la main")
        os.replace(essai, chemin)
    finally:
        essai.unlink(missing_ok=True)
