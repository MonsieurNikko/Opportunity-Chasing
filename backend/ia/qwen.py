"""Adaptateur Qwen local via le serveur compatible OpenAI de Strata (adresse dans reglages.toml).

Appelé par backend.ia pour les équipes réglées sur qwen.
Ne gère aucun relais : il lève une exception si le serveur local est éteint."""

from __future__ import annotations

import json
import urllib.request

from backend.reglages import actuels


def repondre(prompt: str, *, usage: dict | None = None, outils: str = "", agent: str = "", modele: str = "", delai: int = 420) -> str:
    """Qwen 4 sur ce PC : rien ne sort, aucun forfait consommé. Lève une erreur s'il est éteint."""
    base, ouvrir = actuels().local + "/v1", urllib.request.build_opener(urllib.request.ProxyHandler({})).open
    # Un autre programme peut occuper cette adresse : on vérifie avant d'envoyer le dossier.
    with ouvrir(base + "/models", timeout=2) as r:
        modeles = json.load(r)
    if not isinstance(modeles, dict) or not modeles.get("data"):
        raise RuntimeError("aucun modèle local à cette adresse")
    corps = json.dumps({"model": "local", "temperature": 0.2, "max_tokens": 6000,
                        "messages": [{"role": "user", "content": prompt}]}).encode("utf-8")
    with ouvrir(urllib.request.Request(base + "/chat/completions", corps, {"Content-Type": "application/json"}), timeout=delai) as r:
        d = json.load(r)
    if usage is not None and isinstance(d.get("usage"), dict):
        usage.update(input_tokens=d["usage"].get("prompt_tokens"), output_tokens=d["usage"].get("completion_tokens"))
    return d["choices"][0]["message"]["content"] or ""
