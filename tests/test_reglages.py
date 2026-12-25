"""Tests hors ligne de reglages.toml, des textes par langue et de la vérification du modèle local.

Exécutés par pytest. N'appelle aucune vraie IA."""

import functools
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import re
import threading

import pytest

from backend import explication, reglages, serveur, textes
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
    ("delai = 900", "delai = 5", "delai"),
    ("127.0.0.1:8081", "exemple.com:8081", "rester sur ce PC"),
    ("127.0.0.1:8081", "127.0.0.1:8081@exemple.com:80", "rester sur ce PC"),
    ('langue = "fr"', 'langue = "français"', "deux lettres"),
    ("[compte]", "[compte]\ncompte_bancaire = 1", "« compte_bancaire » est inconnu"),
    ('devise = "EUR"', 'devise = "JPY"', "compte, devise"),
    ('courtier = "Trade Republic"', "courtier = 'A\"B'", "compte, courtier"),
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
    source = (RACINE / "backend" / "chasse.py").read_text(encoding="utf-8") + (RACINE / "backend" / "reunion.py").read_text(encoding="utf-8") + (RACINE / "backend" / "serveur.py").read_text(encoding="utf-8") \
        + (RACINE / "backend" / "explication.py").read_text(encoding="utf-8") + (RACINE / "backend" / "suite.py").read_text(encoding="utf-8")
    codes = set(re.findall(r'dire\("(?:travaille|repos|panne|absent|parole|fin)", (?:None|"\w+"), "(\w+)"', source))
    codes |= set(re.findall(r'textes\.dire\("(\w+)"', source)) | set(re.findall(r'(?:self|r)\.equipe[,(] ?"\w+", "(\w+)"', source))
    codes |= {"etudie_graphique", "cherche_web", "cherche_faille", "debat", "prix_perime", "prix_introuvable", "vote_manquant", "vote_contre", "vote_pour",
              "modeles_non_valides", "modeles_ecartes", "mise_invalide", "stop_franchi",
              "verifie_disponibilite", "tr_aucun", "aucune_solide", "ec_inconnu"}
    codes |= set(re.findall(r'return "(ec_\w+)"', (RACINE / "backend" / "regles.py").read_text(encoding="utf-8")))
    codes |= {f"expl_{p}_{v}" for p in ("decision", "agir") for v in ("acheter", "attendre", "eviter")}
    assert len(codes) > 20 and codes <= FR["journal"].keys()
    page = (FRONTEND / "app.js").read_text(encoding="utf-8") + (FRONTEND / "index.html").read_text(encoding="utf-8")
    cles = set(re.findall(r"\bt\('(\w+)'", page)) | set(re.findall(r'data-t(?:-[a-z-]+)?="(\w+)"', page))
    cles |= {"oui", "non"} | {p + v for p in ("", "avis_") for v in ("acheter", "attendre", "eviter")}  # clés composées
    cles |= {"tr_introuvable", "tr_inconnu"}
    assert len(cles) > 30 and cles <= FR["page"].keys()


def test_langues_completes():
    assert {"en", "fr"} <= set(reglages.langues())
    for f in (FRONTEND / "langues").glob("*.json"):
        assert textes.defauts(json.loads(f.read_text(encoding="utf-8")), FR) == [], f.name


@pytest.mark.parametrize("abimer, attendu", [
    (lambda d: d["page"].pop("titre"), "page.titre : manque"),
    (lambda d: d["journal"].update(zzz="x"), "journal.zzz : en trop"),
    (lambda d: d["page"].update(titre=" "), "page.titre. : vide"),
    (lambda d: d["journal"].update(tr_introuvable="{nom}"), "journal.tr_introuvable. : paramètres différents"),
    (lambda d: d["journal"].update(tr_introuvable="{ticker"), "journal.tr_introuvable. : accolade mal fermée"),
    (lambda d: d["page"].update(format_argent="{symbole}{n:d}"), "page.format_argent. : paramètres différents"),
    (lambda d: d["equipes"]["quant"].pop("role"), "equipes.quant.role : manque"),
])
def test_defaut_de_langue_signale(abimer, attendu):
    d = json.loads((FRONTEND / "langues" / "en.json").read_text(encoding="utf-8"))
    abimer(d)
    assert textes.defauts(d, FR) == [attendu]


@pytest.fixture
def en_langue(tmp_path, monkeypatch):
    """Des réglages et des fichiers de langue à part : on peut en changer ou les abîmer."""
    (tmp_path / "langues").mkdir()
    for f in (FRONTEND / "langues").glob("*.json"):
        (tmp_path / "langues" / f.name).write_bytes(f.read_bytes())
    monkeypatch.setattr(textes, "FRONTEND", tmp_path)

    def choisir(langue="en", devise="EUR", courtier="Trade Republic"):
        r = reglages.Reglages(langue, "", 60, {}, devise, courtier)
        monkeypatch.setattr(reglages, "actuels", functools.cache(lambda: r))
        textes.langue_choisie(relire=True)
        return tmp_path / "langues" / f"{langue}.json"
    yield choisir
    textes._verifiee.cache_clear()


@pytest.mark.parametrize("casse", ["pas du JSON", "{}", None])
def test_langue_abimee_revient_au_francais(en_langue, casse):
    f = en_langue()
    assert textes.dire("arretee") == "Meeting stopped." and textes.langue_abimee() == ""
    f.unlink() if casse is None else f.write_text(casse, encoding="utf-8")
    textes.langue_choisie(relire=True)
    assert textes.langue_abimee() == "en" and textes.dire("arretee") == FR["journal"]["arretee"]
    assert "en" in textes.dire("langue_abimee", langue=textes.langue_abimee())


@pytest.mark.parametrize("langue, devise, attendu", [
    ("fr", "EUR", "90 €"), ("fr", "USD", "90 $"), ("en", "EUR", "€90"), ("en", "GBP", "£90"), ("en", "CHF", "CHF\u00a090"), ("fr", "CHF", "90 CHF"),
])
def test_montant_dans_la_devise_et_la_langue(en_langue, langue, devise, attendu):
    en_langue(langue, devise)
    assert textes.argent(90, devise) == attendu
    assert attendu in textes.dire("mise_calculee", mise="90", perte="92")
    assert (devise in textes.consigne_devise()) == (devise != "EUR")


def test_la_consigne_demande_la_langue_choisie(en_langue):
    en_langue()
    assert "« English »" in textes.consigne_equipes() and "acheter, attendre, eviter, oui, non" in textes.consigne_equipes()


@pytest.mark.parametrize("phrase", ["Buy it now.", "It is guaranteed to double.", "You should hold.", "It will go up.", "Zero risk? No risk at all.", "It can lose half.", "You'll make money.", "You’ll earn a lot.", "Consider buying now."])
def test_phrase_anglaise_refusee(en_langue, phrase):
    en_langue()
    assert not explication.phrase_sure(phrase, set())


def test_phrase_anglaise_admise(en_langue):
    en_langue()
    assert explication.phrase_sure("The company makes chips and had $1,500 million in sales over the last 12 months.", {1.5e9})
    assert not explication.phrase_sure("Sales reached 1,500 units.", {1.5})


@pytest.mark.parametrize("texte", [VRAI, VRAI.replace("\n", "\r\n")])
def test_ancien_fichier_sans_compte(tmp_path, texte):
    ancien = re.sub(r"\[compte\][^\[]*", "", texte).rstrip()  # sans retour à la ligne final
    f = copie(tmp_path, ancien)
    assert (reglages.charger(f).devise, reglages.charger(f).courtier) == ("EUR", "Trade Republic")
    reglages.enregistrer({**demande(f), "compte": {"devise": "EUR", "courtier": "Trade Republic"}}, f)
    assert f.read_bytes() == ancien.encode("utf-8")  # rien à changer : rien n'est écrit
    reglages.enregistrer({**demande(f), "langue": "en", "compte": {"devise": "CHF", "courtier": ""}}, f)
    r = reglages.charger(f)
    assert (r.langue, r.devise, r.courtier) == ("en", "CHF", "")
    assert "# TON FICHIER DE CONTRÔLE" in f.read_text(encoding="utf-8")


def test_enregistrer_langue_et_compte_garde_les_commentaires(tmp_path):
    f = copie(tmp_path)
    reglages.enregistrer({**demande(f), "langue": "en", "compte": {"devise": "USD", "courtier": "DEGIRO"}}, f)
    changees = [b for a, b in zip(VRAI.splitlines(), f.read_text(encoding="utf-8").splitlines(), strict=True) if a != b]
    assert [x.split("#")[0].strip() for x in changees] == ['langue = "en"', 'devise = "USD"', 'courtier = "DEGIRO"']
    assert all("#" in x for x in changees)


@pytest.mark.parametrize("change", [{"langue": "xx"}, {"langue": "../x"}, {"compte": {"devise": "JPY"}},
                                    {"compte": {"courtier": 'a"\nb'}}, {"compte": "x"}, {"compte": {"autre": 1}}])
def test_compte_refuse_ne_touche_pas_au_fichier(tmp_path, change):
    f = copie(tmp_path)
    with pytest.raises(ValueError):
        reglages.enregistrer({**demande(f), **change}, f)
    assert f.read_bytes() == VRAI.encode("utf-8")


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
