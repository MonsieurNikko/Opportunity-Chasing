"""Adaptateur Qwen local via le serveur compatible OpenAI de Strata (127.0.0.1:8080).

Appelé par backend.ia pour l'équipe Quant et les petites tâches du décideur.
Ne gère aucun relais : il lève une exception si le serveur local est éteint."""

from __future__ import annotations

import json
from pathlib import Path
import urllib.request

from backend.processus import DELAI_SCRIPT

LOCAL = "http://127.0.0.1:8080/v1/chat/completions"  # Qwen 4 servi par Strata, voir README


def repondre(prompt: str, *, consigne: Path | None = None, outils: str = "", agent: str = "") -> str:
    """Qwen 4 sur ce PC : rien ne sort, aucun forfait consommé. Lève une erreur s'il est éteint."""
    corps = json.dumps({"model": "local", "temperature": 0.2, "max_tokens": 6000,
                        "messages": [{"role": "user", "content": prompt}]}).encode("utf-8")
    ouvrir = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
    with ouvrir(urllib.request.Request(LOCAL, corps, {"Content-Type": "application/json"}), timeout=DELAI_SCRIPT) as r:
        return json.load(r)["choices"][0]["message"]["content"] or ""
