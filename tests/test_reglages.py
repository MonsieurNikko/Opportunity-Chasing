"""Tests hors ligne de reglages.toml, des textes par langue et de la vérification du modèle local.

Exécutés par pytest. N'appelle aucune vraie IA."""

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import re
import string
import threading

import pytest

from backend import reglages, serveur, textes
from backend.chemins import FRONTEND, RACINE, REGLAGES
from backend.ia import qwen

FR = textes.langue("fr")
VRAI = REGLAGES.read_text(encoding="utf-8")


def test_reglages_livres_valides():
    r = reglages.charger()
    assert r.equipes["decideur"].ias == (("claude", "opus"), ("claude", "sonnet"))
    assert r.equipes["veille"].ias == (("claude", "opus"), ("claude", "sonnet"))
    assert r.equipes["quant"].ias == (("codex", "gpt-6.3-astra-high"), ("antigravity", "gemini-4-neon-medium"))
    assert r.equipes["controle"].ias == (("antigravity", "gemini-4-carbon-high"),)


@pytest.mark.parametrize("avant, apres, attendu", [
    ('ia = "antigravity/gemini-4-carbon-high"', 'ia = "copilote"', "equipes.controle, ia"),
    ('[equipes.veille]\nia = "claude/opus"', '[equipes.veille]\nia = "antigravity"', "equipes.veille, ia"),  # le web ne va jamais à une IA qui lit le PC
    ('ia = "claude/opus"', 'ia = "qwen/gros"', "« qwen » seul"),
    ("delai = 420", "delai = 5", "delai"),
    ("127.0.0.1:8081", "exemple.com:8081", "rester sur ce PC"),
    ("127.0.0.1:8081", "127.0.0.1:8081@exemple.com:80", "rester sur ce PC"),
    ('langue = "fr"', 'langue = "xx"', "langue"),
    ('langue = "fr"', "langue = fr", "mal écrit"),
    ("[outils]", "[regles]\nvotes_requis = 0\n[outils]", "« regles » est inconnu"),
    ('ia = "antigravity/gemini-4-carbon-high"', 'ia = "antigravity/gemini-4-carbon-high"\nvote_facultatif = true', "« vote_facultatif » est inconnu"),
])
def test_erreur_claire(tmp_path, avant, apres, attendu):
    assert avant in VRAI
    f = tmp_path / "reglages.toml"
    f.write_text(VRAI.replace(avant, apres, 1), encoding="utf-8")
    with pytest.raises(ValueError, match=re.escape(attendu)):
        reglages.charger(f)


def test_codes_et_cles_existent():
    source = (RACINE / "backend" / "reunion.py").read_text(encoding="utf-8") + (RACINE / "backend" / "serveur.py").read_text(encoding="utf-8") \
        + (RACINE / "backend" / "explication.py").read_text(encoding="utf-8")
    codes = set(re.findall(r'dire\("(?:travaille|repos|panne|absent|parole|fin)", (?:None|"\w+"), "(\w+)"', source))
    codes |= set(re.findall(r'textes\.dire\("(\w+)"', source)) | set(re.findall(r'self\.equipe, "\w+", "(\w+)"', source))
    codes |= {"etudie_graphique", "cherche_web", "cherche_faille", "debat", "prix_perime", "prix_introuvable", "vote_manquant", "vote_contre", "vote_pour",
              "modeles_non_valides", "modeles_ecartes", "mise_invalide", "stop_franchi",
              "verifie_disponibilite", "tr_introuvable_suivant", "tr_introuvable"}
    codes |= {f"expl_{p}_{v}" for p in ("decision", "agir") for v in ("acheter", "attendre", "eviter")}
    assert len(codes) > 20 and codes <= FR["journal"].keys()
    page = (FRONTEND / "app.js").read_text(encoding="utf-8") + (FRONTEND / "index.html").read_text(encoding="utf-8")
    cles = set(re.findall(r"\bt\('(\w+)'", page)) | set(re.findall(r'data-t(?:-[a-z-]+)?="(\w+)"', page))
    cles |= {"oui", "non"} | {p + v for p in ("", "avis_") for v in ("acheter", "attendre", "eviter")}  # clés composées
    cles |= {"tr_introuvable", "tr_inconnu"}
    assert len(cles) > 30 and cles <= FR["page"].keys()


def test_langues_completes():
    champs = lambda x: {c for _, c, _, _ in string.Formatter().parse(x) if c}
    for f in (FRONTEND / "langues").glob("*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        for partie in ("equipes", "ias", "journal", "page"):
            assert d[partie].keys() == FR[partie].keys(), f.name
        for partie in ("journal", "page"):
            assert all(champs(d[partie][k]) == champs(v) for k, v in FR[partie].items()), f.name


def test_autre_programme_sur_le_port_local(monkeypatch):
    """Le dossier ne part jamais vers un programme qui n'est pas un serveur de modèles."""
    recus = []

    class Autre(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")

        def do_POST(self):
            recus.append(self.path)

        def log_message(self, *_):
            pass
    s = HTTPServer(("127.0.0.1", 0), Autre)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    r = reglages.Reglages("fr", f"http://127.0.0.1:{s.server_address[1]}", 60, {})
    monkeypatch.setattr(qwen, "actuels", lambda: r)
    try:
        with pytest.raises(RuntimeError, match="aucun modèle"):
            qwen.repondre("secret")
    finally:
        s.shutdown()
        s.server_close()
    assert recus == []


def copie(tmp_path, texte=VRAI):
    f = tmp_path / "reglages.toml"
    f.write_bytes(texte.encode("utf-8"))
    return f


def demande(f, **change):
    d = {r: {"ia": e["ia"], "relais": e["relais"]} for r, e in reglages.choix(f).items()}
    return {r: {**e, **change.get(r, {})} for r, e in d.items()}


@pytest.mark.parametrize("texte", [VRAI, VRAI.replace("\n", "\r\n")])
def test_enregistrer_ne_change_que_les_ia(tmp_path, texte):
    f = copie(tmp_path, texte)
    reglages.enregistrer(demande(f, controle={"ia": "claude/opus", "relais": "qwen"}), f)
    avant, apres = texte.splitlines(keepends=True), f.read_bytes().decode("utf-8").splitlines(keepends=True)
    changees = [b for a, b in zip(avant, apres, strict=True) if a != b]
    assert [x.split("#")[0].strip() for x in changees] == ['ia = "claude/opus"', 'relais = "qwen"']
    assert reglages.charger(f).equipes["controle"].ias == (("claude", "opus"), ("qwen", ""))
    assert [x.name for x in tmp_path.iterdir()] == ["reglages.toml"]


@pytest.mark.parametrize("change", [
    {"veille": {"ia": "antigravity/gemini-4-neon-medium"}},  # Radar lit le web : jamais une IA qui lit le PC
    {"controle": {"ia": 'claude"\nvote = 0'}}, {"controle": {"ia": ""}}, {"controle": {"ia": None}},
    {"controle": {"ia": "qwen", "relais": "qwen"}}, {"controle": {"delai": 1}},
])
def test_reglage_refuse_ne_touche_pas_au_fichier(tmp_path, change):
    f = copie(tmp_path)
    with pytest.raises(ValueError):
        reglages.enregistrer(demande(f, **change), f)
    assert f.read_bytes() == VRAI.encode("utf-8")


def test_choix_proposes_permis_et_nommes(tmp_path):
    for role, e in reglages.choix(copie(tmp_path)).items():
        assert {x.split("/")[0] for x in e["choix"]} <= set(reglages.PERMISES[role]) and e["ia"] in e["choix"]
    assert set(reglages.PROPOSEES) == FR["ias"].keys()


def test_pas_de_reglage_pendant_une_reunion(monkeypatch):
    salle = serveur.Salle()
    monkeypatch.setattr(salle, "en_cours", lambda: "20260101-000000")
    monkeypatch.setattr(reglages, "enregistrer", lambda d: pytest.fail("fichier modifié"))
    with pytest.raises(RuntimeError):
        salle.regler({})
