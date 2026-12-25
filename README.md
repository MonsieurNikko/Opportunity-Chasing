# Opportunity Chasing

[Read in English](README.en.md)

Vous posez une question sur la bourse. Des équipes d'IA cherchent, se contredisent et votent dans une salle de réunion en 3D. Le Boss vous explique ensuite la décision avec des mots de tous les jours : acheter, attendre ou éviter.

![La salle de réunion : cinq équipes autour de la table, le Boss au milieu](docs/images/salle.png)

Le programme ne passe aucun ordre et ne demande jamais vos identifiants de courtier. Il cherche des paris risqués : vous pouvez perdre toute la somme misée.

## Ouvrir la salle

1. Sous Windows, double-cliquez sur `Ouvrir la salle.cmd`. Ailleurs, lancez `uv run -m backend.serveur`.
2. La page s'ouvre sur `http://127.0.0.1:8765`.
3. Posez votre question, ou cliquez sur « Voir une démo » pour regarder une réunion inventée.

Première fois sur ce PC ? Commencez par [l'installation](#installation).

### Depuis un téléphone

Par défaut, la salle n'est accessible que depuis le PC. Pour l'ouvrir aussi à un téléphone connecté au même réseau :

1. Fermez la salle si elle est ouverte, puis lancez `uv run -m backend.serveur --telephone`.
2. Si Windows affiche une alerte du pare-feu, autorisez l'accès pour les réseaux privés seulement.
3. Sur le téléphone, ouvrez l'adresse affichée dans la fenêtre du programme et entrez le code. Vérifiez que l'adresse affichée est bien celle de votre réseau : avec un VPN actif, ce peut être celle du VPN, coupez-le alors.

Le code sert une seule fois, pendant 5 minutes, et se bloque après 5 erreurs. Le téléphone reste ensuite connecté jusqu'à l'arrêt du programme. Un seul appareil entre par lancement : pour un nouveau code, relancez le programme.

**La connexion est en HTTP, sans chiffrement.** Une personne qui écoute le réseau peut lire le code, les réunions et prendre votre session. Un appareil connecté peut lancer des réunions et changer les réglages, donc dépenser vos forfaits. N'utilisez cette option que sur un réseau de confiance, comme le vôtre à la maison, jamais sur un Wi-Fi public.

## Ce que vous pouvez demander

Le Boss lit la question et n'appelle que les équipes utiles.

| Exemple | Qui travaille | Ce que vous recevez |
|---|---|---|
| « J'achète Nvidia ? » | Toutes les équipes, avec vote | Une décision, une mise et un prix de sortie |
| « J'investis dans quoi ? » | Radar d'abord, puis toutes les équipes sur une entreprise | Un compte rendu du monde et des achats de dirigeants, puis une décision |
| « C'est quoi un stop ? » | Le Boss seul | Une définition courte |
| « Pourquoi Bitcoin baisse ? » | Radar et Alpha | Une explication avec ses sources |
| « Combien je mets sur Nvidia avec 150 € ? » | Vault et Veto | Un calcul, sans conseil d'achat |
| « Une recette de crêpes ? » | Personne | Un refus : hors sujet |

Dans le doute, la réunion complète a lieu.

## Comment ça marche

```mermaid
flowchart TD
    Q["Votre question"] --> TRI{"Le Boss trie"}
    TRI -->|"hors sujet"| NON["Refus poli"]
    TRI -->|"définition, marché, calcul"| REP["Réponse avec sources, sans vote"]
    TRI -->|"acheter, vendre, chercher"| DATA["Collecte : prix, news, trésorerie, mise"]
    DATA --> ALPHA["Alpha étudie le prix"]
    DATA --> RADAR["Radar cherche sur le web"]
    ALPHA --> VETO["Veto attaque leurs avis"]
    RADAR --> VETO
    VETO --> VOTE["Débat, puis vote"]
    VOTE --> REGLE{"Règles fixes en Python"}
    REGLE --> A["Acheter"]
    REGLE --> B["Attendre"]
    REGLE --> C["Éviter"]
    A --> EXP["Le Boss explique, le carnet note"]
    B --> EXP
    C --> EXP
```

Une réunion traite un seul titre, avec un seul tour de débat. Alpha et Radar donnent leur avis sans voir celui de l'autre. Veto lit ensuite les deux et cherche les failles.

Les IA donnent des avis et des votes. La décision, la mise et le prix de sortie sont calculés par des règles Python qu'aucune IA ne peut changer.

### Quand vous ne nommez aucune entreprise

Radar part alors de ce qui se passe dans le monde, et non d'une liste d'entreprises :

1. Des scripts Python lisent environ 210 sources gratuites : grands médias, presse de métier, sources officielles et dates à venir. Ils regardent aussi ce que des dirigeants achètent. Cette partie n'utilise aucune IA.
2. Une petite IA choisit les pages à ouvrir et les points à vérifier sur le web.
3. Une grande IA relie les événements entre eux et propose zéro à cinq entreprises touchées.
4. Un dernier contrôle cherche ce qui contredit le rapport. Les erreurs trouvées sont corrigées et signalées.

Python écarte ensuite les entreprises introuvables chez votre courtier, trop peu échangées ou à court d'argent. S'il en reste plusieurs, les équipes débattent pour en choisir une, puis l'étudient et votent.

La recherche prend 4 à 5 minutes et lit entre 290 000 et 410 000 tokens. Le détail est dans [le déroulé de Radar](docs/RADAR.md).

### Qui utilise quel modèle

| Équipe | Son travail | Modèle principal | Remplaçant en cas de panne |
|---|---|---|---|
| Boss | Trie la question, choisit une piste, explique la décision | Claude Opus | Claude Sonnet |
| Alpha | Tendance, volume, risque et frais | GPT-6.3 Astra (élevé) | Gemini 4 Neon (moyen) |
| Radar | Tour du monde, achats de dirigeants, liens entre événements et risques, avec le web | Claude Opus | Claude Sonnet |
| Veto | Failles, chiffres sans source, pièges | Gemini 4 Carbon (élevé) | Aucun |
| Vault | Mise, frais et prix de sortie | Aucune IA : un calcul Python | Sans objet |
| Oracle | Probabilité de hausse | Chronos 3 Large et Kronos Base, sur votre PC | Aucun, et il ne vote pas pour l'instant |

Les trois équipes qui votent utilisent chacune une autre famille d'IA, pour ne pas faire les mêmes erreurs. Si Alpha passe sur son remplaçant, il partage la famille de Veto (Gemini). Si une équipe n'a pas de remplaçant et tombe en panne, son vote manque : le programme ne peut alors pas répondre « acheter ».

Oracle n'a pas le droit de vote. Le 24 décembre 2026, ses deux modèles ont été testés sur 40 titres et des cours passés depuis septembre 2025 : ils devinent le sens du prix dans 48 à 51 % des cas. Répondre « ça monte » à chaque fois donne 52 à 54 %. Les modèles précédents (`chronos-3-base` et `kronos-small`) avaient échoué au même test.

### Par où passent les modèles

```mermaid
flowchart LR
    R["Réunion"] --> CC["Claude Code<br/>votre forfait"] --> CL["Claude Opus et Sonnet"]
    R --> AR["agent-run et Antigravity<br/>votre forfait Google"] --> GE["Gemini 4 Carbon et Neon"]
    R --> CO["agent-run et Codex<br/>votre forfait ChatGPT"] --> GP["GPT-6.3 Astra"]
    R -.->|"optionnel"| S["Strata<br/>sur votre PC"] --> QW["Qwen 4"]
    R --> PY["Scripts Python<br/>gratuits"] --> YF["Yahoo Finance, flux de news,<br/>événements du monde, essais, SEC"]
```

Aucune clé d'API payante n'est nécessaire : Claude, Gemini et GPT utilisent vos forfaits, avec leurs limites. Par défaut, votre question et le dossier de la réunion partent chez Anthropic, Google et OpenAI. Si vous choisissez Qwen dans « Réglages », le texte de ces équipes reste sur votre PC.

### Choisir les modèles

Dans la page, cliquez sur « Réglages » et choisissez une IA et un remplaçant pour chaque équipe. Vous pouvez aussi modifier `reglages.toml` à la main :

```toml
[equipes.controle]
ia = "antigravity/gemini-4-carbon-high"
relais = ""
delai = 900
```

| Équipe | Noms acceptés |
|---|---|
| Boss | `qwen`, `claude/haiku`, `claude/sonnet`, `claude/opus` |
| Radar | `claude/haiku`, `claude/sonnet`, `claude/opus` |
| Alpha et Veto | Les mêmes que le Boss, `antigravity/<modèle>`, `codex/<modèle>` et `copilot` |

Le changement compte dès la réunion suivante, sans redémarrer. Si une valeur est fausse, la page dit quoi corriger. Gardez une famille différente pour Alpha, Radar et Veto : ils ne feront pas les mêmes erreurs.

### Langue, devise et courtier

Dans « Réglages », choisissez Français ou English : la page se recharge, et les IA répondent dans cette langue. Vous y choisissez aussi la devise de vos montants (EUR, USD, GBP ou CHF) et le nom de votre courtier. La liste des titres n'est lue que pour Trade Republic. Avec un autre courtier, ou aucun, la page vous demande de vérifier chez lui.

Les mêmes valeurs sont dans `reglages.toml` :

```toml
langue = "fr"

[compte]
devise = "EUR"
courtier = "Trade Republic"
```

Le calcul de la mise garde 1 unité de la devise choisie par ordre de frais, et le bilan du carnet reste en euros.

### Règle du verdict

| Verdict | Condition |
|---|---|
| Acheter | Alpha, Radar et Veto votent oui, Oracle ne vote pas non, et le prix est à jour |
| Éviter | Veto et au moins un autre votent non à cause d'un défaut grave |
| Attendre | Tous les autres cas, y compris si un vote manque |

Cette règle n'est pas dans les réglages. Elle se trouve dans `backend/regles.py`.

## Où en est le projet

| Partie | État |
|---|---|
| Salle 3D, démo et explication du Boss | Faites |
| Tri des questions | 53 questions d'essai, 0 erreur avec Claude Opus (24 décembre 2026) comme avec Claude Sonnet |
| Réunion complète avec vote | Deux réunions réelles terminées les 23 et 24 décembre 2026 avec les trois votes, en 6 min 30 et 7 min 15 ; Veto prend plus de la moitié de ce temps |
| Recherche large de Radar | Fonctionne ; plusieurs essais complets le 25 décembre 2026. Deux IA ont noté le potentiel des idées de l'un d'eux : 6,5 et 5 sur 10 |
| Achats de dirigeants | Fonctionnent pour les entreprises américaines ; les grands investisseurs et les élus manquent encore |
| Actions au volume inhabituel, news, essais cliniques, contrats publics | Fonctionnent ; certaines sources refusent parfois de répondre |
| Événements du monde en direct (conflits, cyber, séismes, catastrophes, ports, navires) | Fonctionnent ; une source en panne ne bloque ni les autres ni la réunion |
| Présence du titre dans la liste publique de Trade Republic | Reconnaît les 18 titres essayés ; les cryptos n'y figurent pas, et une absence ne prouve pas tout |
| Choix de l'IA de chaque équipe dans la page | Fait |
| Carnet, qui compare les conseils à un tri automatique | Testé, encore vide |
| Prévision des prix | `chronos-3-large` et `kronos-base` testés le 24 décembre 2026 : moins bons que répondre toujours « ça monte », donc Oracle ne vote pas |

Le travail en cours est dans les [tickets GitHub](https://github.com/MonsieurNikko/Opportunity-Chasing/issues).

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

### Sources des données

- **Catalogue de flux de news** : World Monitor (liste de flux seulement, aucun code copié ni exécuté).
- **Événements du monde en direct** (sans clé) : flux RSS publics pour les conflits, The Record et DataBreaches pour la cyber, USGS pour les séismes, GDACS pour les catastrophes, IMF PortWatch pour les ports, et UKMTO pour les incidents maritimes (Crown copyright, Open Government Licence v3.0).
- **Presse de métier et règles officielles** : énergie, transport maritime, santé, puces, centres de données, journal officiel américain, Commission européenne, OMC.
- **Achats de dirigeants** : OpenInsider, confirmés par Yahoo Finance.
- **Marchés et entreprises** : Yahoo Finance, ClinicalTrials.gov, USAspending, arXiv, Hacker News, liste publique de Trade Republic.

## Qwen 4 local avec Strata (facultatif)

[Strata](https://github.com/Niko1221/Strata) (licence MIT) permet de faire tourner Qwen 4 sur votre PC pour Boss, Alpha ou Veto si vous le choisissez dans « Réglages » (ou `reglages.toml`). Il n'est plus utilisé par défaut. Le premier lancement télécharge environ 27 Go. Le modèle occupe ensuite 10 à 11 Go de mémoire sur la carte graphique, et beaucoup de mémoire vive pendant son chargement : fermez les jeux avant.

Mesure du 24 décembre 2026 sur six dossiers inventés et courts, avec les consignes d'Alpha : 12 réponses lisibles sur 12, 27 secondes en moyenne et 47 au plus. Un vrai dossier est plus long et prend donc plus de temps. Si Qwen est éteint, trop lent ou illisible, le remplaçant choisi dans « Réglages » répond à sa place.

```
strata launch --model compact --family qwen4-35b-a3b --context 32k --vision off --ple q4 --access local --port 8081
```

## Poser une question depuis Claude Code

Ouvrez Claude Code dans ce dossier, puis :

```
/conseil nvidia
/conseil j'ai 150 €
```

## Commandes

| Commande | Résultat |
|---|---|
| `uv run -m backend.serveur` | Ouvre la salle de réunion sur `http://127.0.0.1:8765` |
| `uv run -m backend.serveur --telephone` | Ouvre aussi la salle aux téléphones du réseau local, avec un code d'accès |
| `uv run -m backend.reunion nouvelle` | Lance une réunion (question sur l'entrée standard, option `--montant`) |
| `uv run -m backend.outils.marche scan` | Actions au volume inhabituel |
| `uv run -m backend.outils.marche snapshot NVDA` | Prix et risque d'une action |
| `uv run -m backend.outils.marche mise 150 NVDA` | Mise conseillée, frais et perte possible |
| `uv run -m backend.outils.marche backtest` | Test sur le passé |
| `uv run -m backend.outils.veille news NVDA` | News d'une entreprise et événements du monde en direct |
| `uv run -m backend.outils.collecte --lignes --sans-archive` | Les 250 informations que Radar lirait maintenant |
| `uv run -m backend.outils.investisseurs` | Achats récents de dirigeants |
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

- [docs/RADAR.md](docs/RADAR.md) : la recherche de Radar, étape par étape
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) : organisation des dossiers, contrat du journal et points d'extension
- [SPEC.md](SPEC.md) : le rôle précis de chaque module
- [Le déroulé de la réunion](.claude/skills/conseil/SKILL.md) : les consignes données aux IA
- [PRODUCT.md](PRODUCT.md) : à qui sert le projet et ce qu'il refuse de faire
