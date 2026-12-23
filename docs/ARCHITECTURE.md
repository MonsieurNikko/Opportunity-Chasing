# Architecture

Le front-end affiche la salle en 3D et rejoue un fichier d'événements. Le back-end orchestre une réunion, interroge les outils de collecte et les IA en sous-processus, applique les règles de vote en Python pur et écrit ce journal.

```mermaid
flowchart LR
    F["frontend/<br/>index.html, app.js, salle.js"] <-->|"HTTP local /etat, /lancer"| S["backend/serveur.py"]
    S -->|"python -m backend.reunion"| R["backend/reunion.py"]
    R --> G["backend/regles.py"]
    R --> J["backend/journal.py"]
    S --> J
    J <-->|"evenements.jsonl"| D[("data/reunions/")]
    R --> P["backend/processus.py"]
    R --> IA["backend/ia/"]
    IA --> Q["qwen.py"]
    IA --> CL["claude.py"]
    IA --> AR["agent_run.py"]
    CL --> P
    AR --> P
    P --> O["backend/outils/<br/>marche, veille, carnet, prevision"]
    C["backend/chemins.py"] -.-> S
    C -.-> R
    C -.-> J
    C -.-> P
    C -.-> O
```

## Rôle des dossiers

- `frontend/` : page statique, feuilles de style, scène 3D Three.js (`salle.js`), lecteur d'événements (`app.js`) et scénario de démonstration (`demo.jsonl`). Aucun framework, aucune étape de build, aucune règle métier.
- `backend/` : serveur HTTP local (`serveur.py`), déroulement de la réunion et consignes (`reunion.py`), règles pures de vote et d'extraction JSON (`regles.py`), lecture et écriture du journal (`journal.py`), lancement et arrêt des sous-processus (`processus.py`), constantes de chemins (`chemins.py`).
- `backend/ia/` : choix de l'IA par rôle et bascule vers un relais (`__init__.py`), plus un module par moteur (`qwen.py`, `claude.py`, `agent_run.py`). Chaque adaptateur expose la même fonction `repondre`.
- `backend/outils/` : scripts de collecte et de suivi (`marche.py`, `veille.py`, `carnet.py`, `moniteur.py`) lancés avec `python -m backend.outils.<nom>`, ainsi que `prevision.py`, script PEP 723 autonome lancé avec `uv run --script` pour isoler `torch` et les modèles.
- `tests/` : suite hors ligne `pytest` et script `generer_demo.py` qui produit `frontend/demo.jsonl` avec les vraies règles de vote.
- `data/` : données locales ignorées par Git (journaux de réunions, `carnet.jsonl`, `evaluation_modeles.json`, `moniteur.html`, caches et dépôts externes).
- `docs/` : documentation d'architecture et conventions de suivi pour les agents.

## Contrat du journal

`backend/journal.py` est l'unique pont de données entre une réunion et l'interface. Il écrit `data/reunions/<id>/evenements.jsonl` en ajout seul, une ligne JSON par événement. `GET /etat?id=<id>&depuis=<n>` renvoie les lignes complètes depuis l'indice demandé. `frontend/demo.jsonl` suit le même format.

Chaque ligne contient `n` (entier à partir de 1), `t` (secondes), `type`, `acteur` (identifiant d'équipe ou `null`) et `texte`, complétés selon le type :

| Type | Émetteur | Champs supplémentaires | Effet dans `frontend/app.js` |
|---|---|---|---|
| `debut` | `null` | `montant`, `demo` (optionnel) | Affiche la question au mur et fait entrer les équipes |
| `travaille` | équipe ou `decideur` | aucun | Allume l'écran du poste et anime le personnage |
| `repos` | équipe ou `decideur` | aucun | Arrête la frappe clavier de l'équipe |
| `panne` | équipe ou `decideur` | aucun | Passe l'écran en rouge et note l'erreur |
| `absent` | `prevision` ou `trading` | aucun | Indique que l'équipe n'a pas de mise ou de vote |
| `sujet` | `decideur` | `ticker`, `montant` | Annonce le symbole retenu pour la réunion |
| `entreprise` | `quant` | `ticker`, `prix`, `devise`, `courbe` | Affiche le nom, le prix et la courbe de six mois au mur |
| `parole` | `decideur` ou `trading` | aucun | Affiche une bulle de parole temporaire |
| `avis` | `quant`, `veille`, `controle` | `position`, `confiance` | Affiche la thèse initiale de l'équipe |
| `vote` | votant | `vote` (`oui` ou `non`) | Fait lever la pancarte OUI ou NON |
| `verdict` | `decideur` | `verdict`, `nom`, `ticker`, `prix`, `devise`, `mise_eur`, `perte_max_eur`, `montant_donne`, `stop_prix`, `votes`, `risque`, `evenement`, `sortie`, `liens` | Lève le décideur et ouvre le panneau de décision |
| `fin` | `null` | aucun | Remet la salle au repos et réactive les boutons |

## Comment étendre le projet

### Ajouter une équipe

Ajouter sa consigne métier dans `ROLES` (`backend/reunion.py`), son routage dans `demander` (`backend/ia/__init__.py`) et sa place autour de la table dans `EQUIPES` (`frontend/salle.js`, avec un dessin d'écran dans `dessins`). Si son vote est obligatoire pour autoriser un achat, ajouter sa clé à `VOTANTS` dans `backend/regles.py` puis regénérer `frontend/demo.jsonl` avec `python tests/generer_demo.py`.

### Ajouter une IA

Créer `backend/ia/<nom>.py` avec la fonction `repondre(prompt: str, *, consigne: Path | None = None, outils: str = "", agent: str = "") -> str`. Lever une exception en cas d'indisponibilité ou d'erreur. Brancher ensuite cet adaptateur comme titulaire ou relais dans `demander` ou `petite_tache` (`backend/ia/__init__.py`).

### Ajouter un outil

Créer `backend/outils/<nom>.py` exécutable via `python -m backend.outils.<nom>` et écrivant un seul objet JSON `{"ok": true, ...}` (ou `{"ok": false, "erreur": "..."}` avec code de sortie 1) sur `stdout`. Importer tout chemin de fichier depuis `backend/chemins.py`. Appeler l'outil depuis `Reunion` avec `self.script("<nom>", *args)` et ajouter ses tests hors ligne dans `tests/`.
