# Opportunity Chasing

Plusieurs IA cherchent des paris risqués sur des entreprises et des cryptos, en débattent, puis votent. Vous recevez un seul conseil : acheter, attendre ou éviter.

Le programme ne passe aucun ordre et ne demande jamais vos identifiants de courtier. Vous pouvez perdre toute la somme misée.

## Ouvrir la salle de réunion

Sous Windows, faites un double-clic sur `Ouvrir la salle.cmd`. Vous pouvez aussi lancer `uv run -m backend.serveur` dans un terminal.

La page s'ouvre sur `http://127.0.0.1:8765`. Pour découvrir l'interface sans lancer de vraie réunion, cliquez sur « Voir une démo ».

Vous pouvez aussi poser une question dans Claude Code, ouvert dans ce dossier :

```
/conseil nvidia
/conseil j'ai 150 €
```

La réponse donne la mise, la perte possible, l'événement attendu, la meilleure objection et le moment où sortir.

## Comment se déroule une réunion

```mermaid
flowchart TD
    Q["Vous : « J'ai 150 €, j'achète quoi ? »"] --> S[Scripts : prix, news, santé, mise, prévision]
    S --> A[Alpha<br/>prix, volume, risque]
    S --> B[Radar<br/>web, événements, risques]
    S --> T[Vault<br/>mise et stop, sans vote]
    S --> P[Oracle<br/>vote seulement si validée]
    A --> C[Veto<br/>cherche les failles]
    B --> C
    C --> D((Un tour de débat, puis vote))
    P --> D
    D --> V{Boss : règles Python}
    V --> X[Acheter]
    V --> Y[Attendre]
    V --> Z[Éviter]
    X --> J[Carnet : noté par backend.reunion]
    Y --> J
    Z --> J
```

Une réunion ne traite qu'un seul candidat, avec un seul tour de débat. Alpha et Radar donnent leur avis sans voir celui de l'autre. Veto lit ensuite leurs avis et cherche les failles.

### Les équipes

| Équipe | Programme | Rôle |
|---|---|---|
| Radar (recherche) | Claude avec recherche web | Cherche les événements datés, les sources et les risques |
| Alpha (quant) | Qwen 4 local via Strata, relais Antigravity sur un modèle Gemini | Étudie la tendance, le volume, la volatilité, la liquidité et les frais |
| Veto (contrôle) | Antigravity, grand modèle Gemini | Cherche les failles et les chiffres sans source |
| Vault (mise) | Script de mise (`backend.outils.marche mise`) | Calcule la mise et le stop, sans voter |
| Oracle (prévision) | Modèles (`backend/outils/prevision.py`) | Calcule une probabilité de hausse, vote seulement s'ils sont validés |
| Boss (décideur) | Règles Python (`backend/regles.py`) | Applique la règle du verdict et écrit le carnet |

### Règle du verdict

| Verdict | Condition |
|---|---|
| Acheter | Alpha, Radar et Veto votent oui, Oracle ne vote pas non, et le prix n'est pas périmé |
| Éviter | Veto et au moins un autre votent non à cause d'un défaut grave |
| Attendre | Tous les autres cas, y compris si un vote manque |

Oracle ne vote que si ses modèles ont fait mieux que des repères simples sur des données passées.

## Où en est le projet

| Partie | État |
|---|---|
| Interface de la salle de réunion | Faite, avec une démo intégrée |
| Réunion complète (`backend/reunion.py`) | Codée et testée hors ligne, aucune vraie réunion lancée |
| Recherche d'actions au volume inhabituel | Fonctionne |
| News, essais cliniques, contrats publics, recherche, santé des entreprises | Fonctionne, certaines sources refusent parfois de répondre |
| Carnet des conseils | Testé, encore vide |
| Moniteur (page de suivi) | Fonctionne |
| Prévision des prix | Testée le 23 décembre 2026 : pas mieux que des repères simples, donc Oracle ne vote pas |

## Ce que dit le test sur le passé

La règle de repérage a été rejouée sur 907 achats simulés :

| Mesure | Résultat |
|---|---|
| Gain moyen par achat | +4,17 % |
| Gain médian | −0,3 % |
| Achats gagnants | 48,5 % |
| Pire achat | −57,9 % |
| Actions mondiales, pour comparer | +0,83 % |

Plus d'un achat sur deux a perdu de l'argent, et la moyenne vient de quelques gros gains. Le test ne contient que des entreprises qui existent encore, ce qui embellit le résultat. Il ne teste pas non plus les décisions des IA.

## Installation

Il faut [uv](https://docs.astral.sh/uv/) et Git. La réunion demande aussi Claude Code et la commande locale `agent-run`, qui n'est pas fournie ici.

```
uv sync
git clone --filter=blob:none --sparse https://github.com/koala73/worldmonitor data/worldmonitor
git -C data/worldmonitor sparse-checkout set shared
git -C data/worldmonitor checkout 6a684da7f7104be1b76cceb623419b9b587a855f
```

World Monitor fournit la liste des flux de news. Son code n'est ni copié ni exécuté. Le dossier `data/` reste sur votre PC.

## Réglages

`reglages.toml` choisit l'IA de chaque équipe, son relais, son délai, l'adresse du modèle local et la langue. Le fichier est relu à chaque nouvelle réunion. Une valeur invalide bloque le lancement, et la page dit quoi corriger. Les règles du vote n'y sont pas : elles restent dans `backend/regles.py`.

## Qwen 4 local avec Strata (facultatif)

[Strata](https://github.com/Niko1221/Strata) (licence MIT) permet de faire tourner Qwen 4 sur votre PC pour l'équipe Alpha et la lecture de la question. Cette étape est facultative. Si Strata est éteint, Antigravity prend le relais pour Alpha et Claude pour la lecture de la question. Le premier lancement télécharge environ 27 Go.

```
strata launch --model compact --family qwen4-35b-a3b --context 32k --vision off --ple q4 --access local --port 8081
```

## Commandes

| Commande | Résultat |
|---|---|
| `uv run -m backend.serveur` | Ouvre la salle de réunion sur `http://127.0.0.1:8765` |
| `uv run -m backend.reunion nouvelle` | Lance une réunion (question sur l'entrée standard, option `--montant`) |
| `uv run -m backend.outils.marche scan` | Actions au volume inhabituel |
| `uv run -m backend.outils.marche snapshot NVDA` | Prix et risque d'une action |
| `uv run -m backend.outils.marche mise 150 NVDA` | Mise conseillée, frais et perte possible |
| `uv run -m backend.outils.marche backtest` | Test sur le passé |
| `uv run -m backend.outils.veille news NVDA` | News d'une entreprise |
| `uv run -m backend.outils.veille essais` | Essais cliniques à venir |
| `uv run -m backend.outils.veille contrats` | Contrats publics récents |
| `uv run -m backend.outils.veille recherche` | Publications scientifiques |
| `uv run -m backend.outils.veille sante MLYS` | Trésorerie et achats des dirigeants |
| `uv run -m backend.outils.disponible NVDA` | Titre présent ou non dans la liste publique de Trade Republic |
| `uv run -m backend.outils.carnet score` | Résultat des conseils passés |
| `uv run -m backend.outils.moniteur --boucle 30` | Page de suivi refaite toutes les 30 minutes |
| `uv run --script backend/outils/prevision.py prevoir NVDA --horizon 21` | Prévision de hausse d'un titre |
| `uv run pytest -q` | Tests hors ligne |
| `node --test tests/lecture.test.mjs tests/page.test.mjs` | Tests du lecteur de réunion (Node.js 22 ou plus récent) |

Le moniteur écrit sa page dans `data/moniteur.html`.

## Fichiers à lire ensuite

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) : organisation des dossiers, contrat du journal et points d'extension
- [SPEC.md](SPEC.md) : le rôle précis de chaque module
- [Le déroulé de la réunion](.claude/skills/conseil/SKILL.md) : les consignes données aux IA
- [PRODUCT.md](PRODUCT.md) : à qui sert le projet et ce qu'il refuse de faire
