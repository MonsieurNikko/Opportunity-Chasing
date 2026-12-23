"""Adaptateur vers la commande locale agent-run en lecture seule (Antigravity, Codex, Copilot).

Appelé par backend.ia pour les équipes réglées sur antigravity, codex ou copilot.
Ne décide pas quel agent affecter à une équipe et ne valide pas le JSON retourné."""

from __future__ import annotations

from pathlib import Path
import shutil
import tempfile

from backend.processus import WINDOWS, executer


def trouver_bash() -> str:
    """Le bash de Git : git.exe est dans Git/cmd après un double-clic, dans Git/mingw64/bin depuis Git Bash."""
    git = shutil.which("git") if WINDOWS else None
    candidats = (d / "bin" / "bash.exe" for d in Path(git).parents) if git else ()
    return next((str(b) for b in candidats if b.exists()), "bash")


def repondre(prompt: str, *, consigne: Path | None = None, outils: str = "", agent: str = "", modele: str = "", delai: int = 420) -> str:
    bash = trouver_bash()
    # « …-high » avec l'effort moyen de -l 2 est refusé, puis remplacé sans bruit par le modèle par défaut.
    nom, _, effort = modele.rpartition("-")
    effort = effort if effort in ("low", "medium", "high", "xhigh") else ""
    if agent == "codex" and effort:  # chez Codex, l'effort ne fait pas partie du nom du modèle
        modele = nom
    # Dossier vide hors du projet : l'IA n'y trouve que sa consigne. Ce n'est pas une prison (voir docs/ARCHITECTURE.md).
    with tempfile.TemporaryDirectory(prefix="conseil-", ignore_cleanup_errors=True) as cwd:
        (Path(cwd) / "consigne.md").write_text(prompt, encoding="utf-8")
        return executer([bash, (Path.home() / ".agents/bin/agent-run").as_posix(),
                         *([] if agent == "codex" else [f"--{agent}"]), "--ro", "-l", "2",  # Codex est l'agent par défaut, sans option à lui
                         *(["-m", modele] if modele else []),
                         *(["-e", effort] if effort else []),
                         f"Lis le fichier {Path(cwd).as_posix()}/consigne.md et suis ses consignes. Ne lis aucun autre fichier. "
                         "Réponds seulement par l'objet JSON demandé."], delai=delai, cwd=cwd)
