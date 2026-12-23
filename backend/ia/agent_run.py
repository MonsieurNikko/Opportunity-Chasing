"""Adaptateur vers la commande locale agent-run en lecture seule (Antigravity, Copilot).

Appelé par backend.ia pour l'équipe Contrôle et en relais de Qwen pour l'équipe Quant.
Ne décide pas quel agent affecter à une équipe et ne valide pas le JSON retourné."""

from __future__ import annotations

from pathlib import Path
import shutil

from backend.processus import DELAI_IA, WINDOWS, executer


def repondre(prompt: str, *, consigne: Path | None = None, outils: str = "", agent: str = "antigravity") -> str:
    if consigne is None:
        raise ValueError("fichier de consigne requis pour agent-run")
    if not consigne.exists():
        consigne.write_text(prompt, encoding="utf-8")
    git = shutil.which("git")
    bash = Path(git).parents[2] / "bin" / "bash.exe" if WINDOWS and git else None
    return executer([str(bash) if bash and bash.exists() else "bash", (Path.home() / ".agents/bin/agent-run").as_posix(),
                     f"--{agent}", "--ro", "-l", "2",
                     *(["-m", "gemini-4-neon-medium"] if agent == "antigravity" else []),
                     f"Lis le fichier {consigne.as_posix()} et suis ses consignes. Ne lis aucun autre fichier. "
                     "Réponds seulement par l'objet JSON demandé."], delai=DELAI_IA)
