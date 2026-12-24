"""Compare Radar à une recherche web directe. Lance réellement Codex via agent-run."""
import argparse
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

DEMARRAGE = time.perf_counter()
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import radar
from backend.ia.agent_run import trouver_bash
from backend.journal import ecrire
from backend.processus import EchecCommande, executer
from backend.regles import extraire_json


def pic_memoire():
    if sys.platform != "win32":
        import resource
        taille = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return taille / (2**20 if sys.platform == "darwin" else 1024)
    import ctypes
    from ctypes import wintypes

    class Compteurs(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("defauts", wintypes.DWORD),
                    ("pic", ctypes.c_size_t), ("autres", ctypes.c_size_t * 7)]

    compteurs = Compteurs(cb=ctypes.sizeof(Compteurs))
    k32 = ctypes.windll.kernel32
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    lire = ctypes.windll.psapi.GetProcessMemoryInfo
    lire.argtypes = [wintypes.HANDLE, ctypes.POINTER(Compteurs), wintypes.DWORD]
    if not lire(k32.GetCurrentProcess(), ctypes.byref(compteurs), compteurs.cb):
        raise ctypes.WinError()
    return compteurs.pic / 2**20


def codex(prompt, *, modele="", outils="", sources=None, usage=None, delai=240, **options):
    """Adaptateur d'essai : Sol synthétise, un modèle niveau 1 recherche les compléments."""
    niveau = "1" if modele == "sonnet" else "2"
    registre = Path(os.environ.get("AGENTS_HOME") or Path.home() / ".agents")
    with tempfile.TemporaryDirectory(prefix="radar-essai-") as tmp:
        consigne = Path(tmp) / "consigne.md"
        consigne.write_text(prompt, encoding="utf-8")
        cmd = [trouver_bash(), (registre / "bin/agent-run").as_posix(), "-p", "codex",
               "--ro", "-l", niveau, *(["--web"] if outils else []),
               *(["-m", "gpt-6.2-sol", "-e", "medium"] if niveau == "2" else []),
               f"Lis uniquement {consigne.as_posix()} et suis sa consigne. "
               + ("Utilise la recherche web si nécessaire. " if outils else "Sans recherche web. ")
               + "Réponds uniquement en JSON."]
        try:
            sortie = executer(cmd, delai=delai, cwd=Path(tmp))
        except EchecCommande as erreur:
            if "quota" in str(erreur).lower() or "QUOTA" in erreur.sortie:
                raise SystemExit(75) from erreur
            raise
    ident = re.findall(r"\[agent-run ([\w-]+) ", sortie)
    if not ident:
        raise RuntimeError("Journal agent-run absent")
    with (registre / "ledger.jsonl").open(encoding="utf-8") as journal:
        entree = next((json.loads(l) for l in journal if ident[-1] in l
                       and json.loads(l).get("id") == ident[-1]), None)
    if not entree:
        raise RuntimeError("Mesures manquantes")
    if usage is not None:
        usage.update(modele=entree["model"], **entree.get("usage", {}))
    with Path(entree["log"]).open(encoding="utf-8") as trace:
        for ligne in trace:
            try:
                evenement = json.loads(ligne)
            except json.JSONDecodeError:
                continue
            if sources is not None and evenement.get("type") == "item.completed":
                item = evenement.get("item", {})
                if item.get("type") == "web_search":
                    sources.update(r["url"] for r in item.get("results", []) if isinstance(r.get("url"), str))
            if usage is not None and evenement.get("type") == "turn.completed":
                usage.update(evenement.get("usage", {}))
    return sortie


def mesurer(question, dossier, sans_ia=False, complements=1, temoin_existant=None, synthese_web=False,
            froid=False, collecte_existante=None):
    dossier.mkdir(parents=True, exist_ok=True)
    demarrage = time.perf_counter() - DEMARRAGE
    if collecte_existante:
        mesures = json.loads((collecte_existante / "mesures.json").read_text(encoding="utf-8"))
        if mesures["question"] != question:
            raise ValueError("La collecte doit correspondre à la même question")
        donnees = json.loads((collecte_existante / "collecte.json").read_text(encoding="utf-8"))
        collecte_s, preparation_s = mesures["collecte_s"], mesures["preparation_s"]
    else:
        debut = time.perf_counter()
        collecte = radar.collecter(dossier / "cache_froid.json", actualiser=True) if froid else radar.collecter()
        collecte_s = time.perf_counter() - debut
        debut = time.perf_counter()
        donnees = radar.preparer(question, collecte)
        preparation_s = time.perf_counter() - debut
    bilan = {"question": question, "demarrage_s": round(demarrage, 3), "collecte_s": round(collecte_s, 2),
             "preparation_s": round(preparation_s, 2),
             "pic_memoire_processus_python_mio": round(pic_memoire(), 2),
             "sujets": len(donnees["sujets"]),
             "extraits_rss": sum(len(s.get("extraits", {})) for s in donnees["sujets"]),
             "documents_web": len(donnees["documents_web"]),
             "sources_en_erreur": len(donnees["sources_en_erreur"]),
             "documents_en_erreur": len(donnees["documents_en_erreur"])}
    if collecte_existante:
        bilan["collecte_reutilisee"] = str(collecte_existante)
    ecrire(dossier / "collecte.json", json.dumps(donnees, ensure_ascii=False))

    def noter(statut):
        bilan["statut"] = statut
        ecrire(dossier / "mesures.json", json.dumps(bilan, ensure_ascii=False, indent=2))

    noter("collecte_prete")
    print(json.dumps(bilan, ensure_ascii=False), flush=True)
    if not sans_ia:
        debut = time.perf_counter()
        try:
            resultat = radar.rechercher(question, donnees, repondre=codex, complements=complements,
                                        synthese_web=synthese_web)
        except SystemExit as exc:
            if exc.code == 75:
                noter("quota_radar")
                print("Quota atteint. Collecte et mesures conservées.", flush=True)
            raise
        bilan["radar_s"] = round(time.perf_counter() - debut + collecte_s + bilan["preparation_s"], 2)
        ecrire(dossier / "radar.json", json.dumps(resultat, ensure_ascii=False, indent=2))
        noter("radar_termine")
        print("Radar terminé", bilan["radar_s"], "s", flush=True)

        if temoin_existant:
            mesures = json.loads((temoin_existant / "mesures.json").read_text(encoding="utf-8"))
            if mesures["question"] != question:
                raise ValueError("Le témoin doit répondre à la même question")
            temoin = json.loads((temoin_existant / "temoin.json").read_text(encoding="utf-8"))
            bilan["temoin_s"] = mesures["temoin_s"]
            bilan["temoin_reutilise"] = str(temoin_existant)
        else:
            debut, usage, sources = time.perf_counter(), {}, set()
            try:
                reponse = codex(
                    f"Nous sommes le {time.strftime('%Y-%m-%d')}. Question : {question}\n"
                    "Recherche web ordinaire. Réponds en français, avec faits importants, dates, incertitudes, "
                    'sources pertinentes et exactes. Sans conseil financier. JSON uniquement : '
                    '{"faits":[{"texte":"...","sources":["https://..."]}],"limites":["..."]}',
                    modele="opus", outils="WebSearch,WebFetch", sources=sources, usage=usage, delai=420)
            except SystemExit as exc:
                if exc.code == 75:
                    noter("quota_temoin")
                    print("Quota atteint. Rapport Radar conservé.", flush=True)
                raise
            temoin = extraire_json(reponse, "faits")
            temoin["appels"] = [usage]
            temoin["liens_absents_de_la_trace"] = [
                u for fait in temoin["faits"] for u in fait["sources"] if u not in sources]
            bilan["temoin_s"] = round(time.perf_counter() - debut, 2)
        ecrire(dossier / "temoin.json", json.dumps(temoin, ensure_ascii=False, indent=2))
    noter("collecte_terminee" if sans_ia else "termine")
    print(json.dumps(bilan, ensure_ascii=False))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question")
    parser.add_argument("--dossier", type=Path, required=True)
    parser.add_argument("--sans-ia", action="store_true")
    parser.add_argument("--complements", type=int, choices=range(4), default=1)
    parser.add_argument("--temoin-existant", type=Path)
    parser.add_argument("--synthese-web", action="store_true")
    parser.add_argument("--froid", action="store_true", help="cache séparé pour mesurer le premier chargement")
    parser.add_argument("--collecte-existante", type=Path)
    args = parser.parse_args()
    mesurer(args.question, args.dossier, args.sans_ia, args.complements, args.temoin_existant, args.synthese_web,
            args.froid, args.collecte_existante)
