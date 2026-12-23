# Opportunity Chasing

Plusieurs IA cherchent des paris risqués sur des entreprises et des cryptos, en débattent, puis votent. Vous recevez un seul conseil : acheter, attendre ou éviter.

Le programme ne passe aucun ordre et ne demande jamais vos identifiants de courtier. Vous pouvez perdre toute la somme misée.

## Comment se déroule une réunion

```mermaid
flowchart TD
    Q["Vous : « J'ai 150 €, j'achète quoi ? »"] --> D[Les scripts récupèrent les prix et les news]
    D --> A[Quant<br/>prix, volume, risque]
    D --> B[Veille<br/>news, essais cliniques, événements]
    D --> P[Prévision<br/>hausse ou baisse]
    A --> C[Contrôle<br/>cherche les failles]
    B --> C
    C --> T((Débat, puis vote))
    P --> T
    T --> V{Verdict}
    V --> X[Acheter]
    V --> Y[Attendre]
    V --> Z[Éviter]
    X --> J[Carnet : le conseil est noté plus tard]
    Y --> J
    Z --> J
```

Quant et Veille donnent leur avis sans voir celui de l'autre. Le débat dure deux tours au maximum.

| Verdict | Condition |
|---|---|
| Acheter | Quant, Veille et Contrôle votent oui, et Prévision ne vote pas non |
| Éviter | Contrôle et au moins un autre votent non à cause d'un défaut grave |
| Attendre | Tous les autres cas |

Prévision ne vote que si ses modèles ont fait mieux que des repères simples sur des données passées. Claude anime la réunion et annonce le verdict, sans voter.

## Demander un conseil

Dans Claude Code, ouvert dans ce dossier :

```
/conseil nvidia
/conseil j'ai 150 €
```

La réponse donne la mise, la perte possible, l'événement attendu, la meilleure objection et le moment où sortir.

## Où en est le projet

| Partie | État |
|---|---|
| Recherche d'actions au volume inhabituel | Fonctionne |
| News, essais cliniques, contrats publics, recherche, santé des entreprises | Fonctionne, certaines sources refusent parfois de répondre |
| Carnet des conseils | Testé, encore vide |
| Moniteur (page de suivi) | Fonctionne |
| Réunion complète | Écrite, jamais lancée en vrai |
| Prévision des prix | Évaluation en cours, sans résultat |
| Page animée de la réunion | Pas encore construite |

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

## Commandes

| Commande | Résultat |
|---|---|
| `uv run marche.py scan` | Actions au volume inhabituel |
| `uv run marche.py snapshot NVDA` | Prix et risque d'une action |
| `uv run marche.py mise 150 NVDA` | Mise conseillée, frais et perte possible |
| `uv run marche.py backtest` | Test sur le passé |
| `uv run veille.py news NVDA` | News d'une entreprise |
| `uv run veille.py essais` | Essais cliniques à venir |
| `uv run veille.py contrats` | Contrats publics récents |
| `uv run veille.py recherche` | Publications scientifiques |
| `uv run veille.py sante MLYS` | Trésorerie et achats des dirigeants |
| `uv run carnet.py score` | Résultat des conseils passés |
| `uv run moniteur.py --boucle 30` | Page de suivi refaite toutes les 30 minutes |
| `uv run pytest -q test_marche.py test_veille_carnet.py` | Tests, sans connexion |

Le moniteur écrit sa page dans `data/moniteur.html`.

## Fichiers à lire ensuite

- [SPEC.md](SPEC.md) : le rôle précis de chaque script
- [Le déroulé de la réunion](.claude/skills/conseil/SKILL.md) : les consignes données aux IA
- [PRODUCT.md](PRODUCT.md) : à qui sert le projet et ce qu'il refuse de faire
