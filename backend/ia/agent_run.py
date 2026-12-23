"""Adaptateur vers la commande locale agent-run en lecture seule (Antigravity, Copilot).

Appelé par backend.ia pour les équipes réglées sur antigravity ou copilot.
Ne décide pas quel agent affecter à une équipe et ne valide pas le JSON retourné."""

from __future__ import annotations

from pathlib import Path
import shutil
import tempfile

from backend.processus import WINDOWS, executer


def repondre(prompt: str, *, consigne: Path | None = None, outils: str = "", agent: str = "", modele: str = "", delai: int = 420) -> str:
    git = shutil.which("git")
    bash = Path(git).parents[2] / "bin" / "bash.exe" if WINDOWS and git else None
    # Dossier vide hors du projet : l'IA n'y trouve que sa consigne. Ce n'est pas une prison (voir docs/ARCHITECTURE.md).
    with tempfile.TemporaryDirectory(prefix="conseil-", ignore_cleanup_errors=True) as cwd:
        (Path(cwd) / "consigne.md").write_text(prompt, encoding="utf-8")
        return executer([str(bash) if bash and bash.exists() else "bash", (Path.home() / ".agents/bin/agent-run").as_posix(),
                         f"--{agent}", "--ro", "-l", "2",
                         *(["-m", modele] if modele else []),
                         f"Lis le fichier {Path(cwd).as_posix()}/consigne.md et suis ses consignes. Ne lis aucun autre fichier. "
                         "Réponds seulement par l'objet JSON demandé."], delai=delai, cwd=cwd)
