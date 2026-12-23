"""Mesure les erreurs du vrai tri sur tests/questions_tri.json. Appelle les IA : à lancer à la main.

`uv run python tests/mesurer_tri.py`"""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.reunion import Reunion


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    cas = json.loads((Path(__file__).parent / "questions_tri.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as dossier:
        reunion = Reunion(Path(dossier))

        def trier(q: dict) -> str:
            try:
                return reunion.comprendre(q["question"])["type"]
            except Exception as e:  # une panne compte comme une erreur, les autres questions continuent
                return f"panne ({e})"

        with ThreadPoolExecutor(4) as ex:
            resultats = list(ex.map(trier, cas))
    graves, autres = [], []
    for q, obtenu in zip(cas, resultats):
        attendu = q["type"]
        if obtenu != attendu:
            grave = attendu in ("achat", "hors_sujet")  # achat manqué, ou hors sujet accepté
            (graves if grave else autres).append(f"  attendu {attendu}, obtenu {obtenu} : {q['question']}")
    print(f"{len(cas)} questions, {len(graves) + len(autres)} erreurs")
    for titre, liste in (("Graves", graves), ("Autres", autres)):
        print(f"{titre} : {len(liste)}", *liste, sep="\n")
    return 1 if graves else 0


if __name__ == "__main__":
    raise SystemExit(main())
