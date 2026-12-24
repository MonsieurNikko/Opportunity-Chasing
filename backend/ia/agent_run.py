"""Adaptateur vers la commande locale agent-run en lecture seule (Antigravity, Codex, Copilot).

Appelé par backend.ia pour les équipes réglées sur antigravity, codex ou copilot.
Ne décide pas quel agent affecter à une équipe et ne valide pas le JSON retourné."""

from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import tempfile

from backend.journal import lire
from backend.processus import EchecCommande, WINDOWS, executer


def relever(sortie, agent, usage):
    """Le résumé d'agent-run sur stdout identifie l'appel, même en parallèle."""
    ids = re.findall(r"\[agent-run ([\w-]+) " + re.escape(agent) + r" (?:\w+ )?exit=", sortie)
    if usage is None or len(ids) != 1:
        return
    registre = Path(os.environ.get("AGENTS_HOME") or Path.home() / ".agents") / "ledger.jsonl"
    try:
        with registre.open(encoding="utf-8", errors="replace") as f:
            lignes = [d for ligne in f if ids[0] in ligne and (d := lire(ligne)) and d.get("id") == ids[0]]
    except OSError:
        return
    if len(lignes) != 1 or lignes[0].get("agent") != agent:
        return
    d = lignes[0]
    if isinstance(d.get("usage"), dict):
        usage.update(input_tokens=d["usage"].get("input_tokens"), output_tokens=d["usage"].get("output_tokens"))
    if d.get("model") == "défaut":
        usage["ia"] = agent


def trouver_bash() -> str:
    """Le bash de Git : git.exe est dans Git/cmd après un double-clic, dans Git/mingw64/bin depuis Git Bash."""
    git = shutil.which("git") if WINDOWS else None
    candidats = (d / "bin" / "bash.exe" for d in Path(git).parents) if git else ()
    return next((str(b) for b in candidats if b.exists()), "bash")


def repondre(prompt: str, *, usage: dict | None = None, outils: str = "", agent: str = "", modele: str = "", delai: int = 420) -> str:
    bash = trouver_bash()
    # « …-high » avec l'effort moyen de -l 2 est refusé, puis remplacé sans bruit par le modèle par défaut.
    nom, _, effort = modele.rpartition("-")
    effort = effort if effort in ("low", "medium", "high", "xhigh") else ""
    if agent == "codex" and effort:  # chez Codex, l'effort ne fait pas partie du nom du modèle
        modele = nom
    # Dossier vide hors du projet : l'IA n'y trouve que sa consigne. Ce n'est pas une prison (voir docs/ARCHITECTURE.md).
    with tempfile.TemporaryDirectory(prefix="conseil-", ignore_cleanup_errors=True) as cwd:
        (Path(cwd) / "consigne.md").write_text(prompt, encoding="utf-8")
        cmd = [bash, (Path.home() / ".agents/bin/agent-run").as_posix(),
               *([] if agent == "codex" else [f"--{agent}"]), "--ro", "-l", "2",
               *(["-m", modele] if modele else []),
               *(["-e", effort] if effort else []),
               f"Lis le fichier {Path(cwd).as_posix()}/consigne.md et suis ses consignes. Ne lis aucun autre fichier. "
               "Tout est dedans : aucune recherche web, aucun autre outil. "
               "Réponds seulement par l'objet JSON demandé."]
        try:
            sortie = executer(cmd, delai=delai, cwd=cwd)
        except EchecCommande as e:
            relever(e.sortie, agent, usage)
            raise
        relever(sortie, agent, usage)
        return sortie
