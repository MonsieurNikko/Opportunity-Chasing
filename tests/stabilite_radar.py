"""Pose plusieurs fois la même question à Radar et compte les entreprises communes. À lancer à la main : consomme des tokens.

    python tests/stabilite_radar.py "J'ai 150 €, j'investis dans quoi ?" --dossier data/evaluation_radar/stabilite"""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import radar


def bilan(listes: list[list[str]]) -> dict:
    """`recouvrement` : part moyenne d'entreprises communes entre deux essais, de 0 à 1."""
    paires = [len({*a} & {*b}) / len({*a} | {*b}) for a, b in combinations(listes, 2) if a or b]
    return {"recouvrement": round(sum(paires) / len(paires), 2) if paires else None, "minimum": round(min(paires), 2) if paires else None,
            "presence": dict(Counter(t for x in listes for t in set(x)).most_common()), "listes": listes}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("question")
    p.add_argument("--essais", type=int, default=3)
    p.add_argument("--dossier", type=Path, required=True)
    p.add_argument("--collecte", type=Path, help="collecte.json d'une mesure passée : indispensable pour comparer avant et après")
    p.add_argument("--large", action="store_true", help="collecte large en Python, puis tri, vérifications et stratège")
    a = p.parse_args()
    a.dossier.mkdir(parents=True, exist_ok=True)
    brute = json.loads(a.collecte.read_text(encoding="utf-8")) if a.collecte else radar.collecter()
    (a.dossier / "collecte.json").write_text(json.dumps(brute, ensure_ascii=False), encoding="utf-8")
    dossier = radar.preparer(a.question, brute)  # le même pour tous : seul le modèle varie

    if a.large:
        from backend.outils import collecte, investisseurs as inv_mod
        lue = a.dossier / "large.json"
        large = json.loads(lue.read_text(encoding="utf-8")) if lue.exists() else collecte.choisir(collecte.collecter_large()["elements"])
        lue.write_text(json.dumps(large, ensure_ascii=False), encoding="utf-8")
        lu_inv = a.dossier / "investisseurs.json"
        inv = json.loads(lu_inv.read_text(encoding="utf-8")) if lu_inv.exists() else inv_mod.collecter()["lignes"]
        lu_inv.write_text(json.dumps(inv, ensure_ascii=False), encoding="utf-8")

    def essai(n: int):
        debut = time.monotonic()
        try:
            r = radar.rechercher(a.question, dossier, **({"large": large, "investisseurs": inv, "complements": 0} if a.large else {"synthese_web": True}))
        except Exception as e:
            print(f"essai {n} : {e}", file=sys.stderr)
            return None
        (a.dossier / f"radar-{n}.json").write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"essai {n} : {time.monotonic() - debut:.0f} s", r["appels"], file=sys.stderr)
        return [x["ticker"] for x in r["pistes"]]
    with ThreadPoolExecutor(3) as ex:
        listes = [x for x in ex.map(essai, range(1, a.essais + 1)) if x is not None]
    resultat = bilan(listes)
    (a.dossier / "stabilite.json").write_text(json.dumps(resultat, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(resultat, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
