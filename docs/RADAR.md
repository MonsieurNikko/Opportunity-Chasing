# Le déroulé de Radar

Radar est l'équipe de recherche. Il lit ce qui se passe dans le monde, regarde ce que des dirigeants achètent, puis dit ce qu'il en pense. Il ne décide pas d'un achat : les autres équipes et le Boss le font après lui.

Ce document décrit le code tel qu'il est. Ce qui manque encore est listé [à la fin](#ce-qui-manque-encore).

## Trois chemins selon la question

| Question | Exemple | Ce que fait Radar |
|---|---|---|
| Large | « J'investis dans quoi ? » | La recherche complète décrite ici |
| Sur un secteur ou un sujet | « Quoi de neuf dans la santé ? » | Une collecte ciblée, puis une seule IA qui lit et cherche sur le web |
| Sur une entreprise nommée | « J'achète Nvidia ? » | Pas de rapport : Radar donne un avis et un vote dans la réunion |

`radar.termes_question` fait la différence entre les deux premières : si la question ne contient aucun mot de sujet, elle est large. Si aucune source ne répond, une question large passe par la recherche ciblée.

## Vue d'ensemble d'une question large

```mermaid
flowchart TD
    Q["Question large"] --> C1["1a. Collecte du monde<br/>Python"]
    Q --> C2["1b. Achats de dirigeants<br/>Python"]
    C1 --> T["2. Choix de 250 informations<br/>Python"]
    T --> TRI["3. Tri : quoi ouvrir, quoi vérifier<br/>petite IA"]
    TRI --> P["4a. Ouverture des pages<br/>Python"]
    TRI --> W["4b. Quatre recherches web<br/>petite IA"]
    P --> S["5. Synthèse<br/>grande IA"]
    W --> S
    C2 --> S
    S --> K["6. Contrôle<br/>petite IA avec le web"]
    K --> R["7. Corrections et preuves<br/>Python"]
    R --> Y["8. Prix et avis des analystes<br/>Python"]
    Y --> F["Rapport affiché et transmis"]
```

La petite IA est le remplaçant choisi pour Radar dans « Réglages » (Claude Sonnet par défaut). La grande IA est son modèle principal (Claude Opus par défaut).

## Les étapes

### 1. Collecter

Deux collectes partent en même temps, sans IA.

**Le monde** (`backend/outils/collecte.py`) lit environ 210 sources gratuites :

| Famille | Exemples |
|---|---|
| Grands médias | Google News, BBC, Al Jazeera, CNBC |
| Presse de métier | Utility Dive, World Nuclear News, gCaptain, Hellenic Shipping News, BioPharma Dive, DatacenterDynamics |
| Sources officielles | Fed, Banque d'Angleterre, OMS, Commission européenne, OMC, journal officiel américain |
| Dates à venir | Réunions de la Fed, statistiques américaines, résultats d'entreprises, lancements spatiaux |
| Paris et contrats | Kalshi, contrats publics américains |

Un pari est une opinion. La consigne interdit à l'IA de s'en servir comme preuve.

**Les achats de dirigeants** (`backend/outils/investisseurs.py`) :

1. OpenInsider donne les entreprises où plusieurs dirigeants ont acheté des actions.
2. Yahoo Finance doit confirmer au moins deux acheteurs différents sur les 45 derniers jours. Sinon, la ligne est retirée.
3. Le nombre affiché est un minimum : « au moins 8 personnes ».
4. Si la source est en panne, Radar reprend sa dernière liste, à condition qu'elle ait 7 jours au plus, et donne sa date. Sans liste, il écrit qu'il ne sait pas.

Si Yahoo ne répond que pour une partie des entreprises, la liste est plus courte et le rapport ne le dit pas encore.

### 2. Choisir 250 informations

Python réserve des places pour que les gros titres ne prennent pas tout :

| Places | Pour |
|---|---|
| Jusqu'à 36 | Événements à venir |
| Jusqu'à 10 | Paris de Kalshi |
| Jusqu'à 4 | Contrats publics |
| 60 en priorité | Presse de métier et règles officielles |
| Le reste | Tous les autres thèmes, chacun à son tour |

Une place vide revient aux autres. Dans chaque thème, deux nouvelles reprises par plusieurs journaux sont suivies d'une nouvelle peu reprise. Les 250 informations restent consultables sous le rapport.

### 3. Trier

La petite IA reçoit les 250 lignes et rend deux choses :

- jusqu'à 25 documents à ouvrir, dont au moins dix sujets peu connus ;
- quatre questions à vérifier sur le web.

Les quatre questions ont chacune un rôle :

1. la dernière décision de la Fed et l'inflation américaine ;
2. et 3. un signal peu repris, avec l'entreprise la plus exposée et la prochaine date qui compte ;
4. un changement lent ou une échéance oubliée.

### 4. Ouvrir et vérifier

Python ouvre les pages pendant que la petite IA fait les quatre recherches, en deux groupes. Une page bloquée est laissée de côté : Radar ne contourne ni blocage ni certificat. Un lien donné par l'IA est refusé s'il ne vient pas de sa recherche.

### 5. Relier et conclure

La grande IA lit tout une seule fois et écrit le rapport. Ses consignes principales :

- partir des événements, jamais d'une liste d'entreprises ;
- dire ce qui s'est passé, où on en est et ce qu'elle attend ;
- donner pour chaque lien un chiffre ou un signe à surveiller, une date et ce qui lui donnerait tort ;
- ne jamais inventer un chiffre ;
- faire partir au moins la moitié des liens d'un signal peu visible ;
- dire ce que le marché semble déjà savoir et ce qu'il peut encore découvrir ;
- ne pas relier un achat de dirigeant à un événement sans document qui en donne la raison.

### 6. Contrôler

La petite IA relit les entreprises proposées, les événements non confirmés et, si elle n'est pas confirmée, la réponse principale. Elle cherche la source d'origine et ce qui contredit l'idée. Elle rend un verdict par élément.

| Verdict | Ce que fait Python |
|---|---|
| Confirmé | Ajoute la source trouvée |
| À corriger | Affiche la correction et, si l'IA cite le passage exact, le réécrit partout où il apparaît |
| Contredit | Retire l'idée et l'indique dans « Corrigé après vérification » |
| Non trouvé | Ne change rien |

La réponse principale n'est jamais retirée. Si elle est contredite, elle est corrigée ou signalée.

### 7. Marquer les preuves

| Marque | Condition |
|---|---|
| Officiel | Un document officiel cité dit le fait |
| Deux sources | Deux sites différents le disent |
| Pas confirmé | Tout le reste |

Une marque ne monte après le contrôle que si celui-ci a trouvé les sources nécessaires. Pendant ce contrôle, deux sous-domaines d'un même site comptent pour un seul. Python compte les sites, mais c'est l'IA qui juge si un document est officiel ou si deux articles reprennent la même dépêche.

### 8. Ajouter les prix

Python lit Yahoo Finance pour chaque entreprise proposée : prix, évolution sur un an, prochains résultats et objectif médian des analystes, s'ils sont au moins trois. Il retire les fonds et les symboles qui désignent une autre entreprise. L'avis des analystes sert de repère, pas de preuve.

## Ce que contient le rapport

La page affiche, dans cet ordre :

1. La réponse courte, avec sa marque de preuve.
2. La conclusion de Radar et les corrections faites après vérification.
3. **Dossier 1, le monde** : un point par domaine, les événements détaillés, puis ce qui agit sur quoi.
4. **Dossier 2, les investisseurs** : ce que les dirigeants achètent.
5. Les entreprises touchées, cinq au plus. Zéro est une réponse valable.
6. Les limites et la liste des informations lues.

Le monde, les événements, les liens et les achats de dirigeants sont fermés au départ : leur titre donne leur nombre et les ouvre. La réponse, la conclusion, les corrections et les entreprises touchées se lisent sans clic.

Un lien porte la mention « prouvé » ou « hypothèse ». Le rapport ne donne aucun ordre d'achat.

## Ce qui se passe après

```mermaid
flowchart LR
    R["Rapport de Radar"] --> F{"Filtres fixes<br/>Python"}
    F -->|"aucune ne passe"| X["La réunion s'arrête"]
    F -->|"une seule"| E["Étude complète"]
    F -->|"plusieurs"| D["Débat des équipes"] --> E
    E --> V["Vote, puis règle du verdict"]
```

Une entreprise est écartée si elle est introuvable chez le courtier, si son prix est absent ou périmé, si elle s'échange trop peu ou s'il lui reste moins de 6 mois de trésorerie. Si la liste du courtier ne répond pas pour une entreprise alors qu'une autre est vérifiée, la première est aussi écartée. L'entreprise étudiée n'est donc pas toujours celle que Radar trouvait la mieux appuyée. Le 25 décembre 2026, Radar préférait Matador, mais seule Talen Energy a passé les filtres.

Pendant le débat entre plusieurs entreprises, les équipes reçoivent la conclusion, les liens, le tour du monde, les achats de dirigeants et les corrections. Pour l'étude finale, elles reçoivent seulement ce qui concerne l'entreprise choisie. S'il n'en reste qu'une dès le départ, il n'y a pas de débat et elles ne voient donc jamais le reste du rapport. Le champ sous le rapport permet ensuite de poser des questions à Radar.

## Quand quelque chose tombe en panne

| Panne | Effet |
|---|---|
| Une source du monde ou un cours de marché | Les autres continuent. La panne n'apparaît pas toujours dans le rapport |
| Le tri ou une recherche | Le rapport sort avec moins d'informations et le dit dans ses limites |
| Le contrôle | Le rapport sort sans contrôle et le dit |
| Yahoo Finance, à la fin | Les entreprises restent, sans prix ni vérification du symbole, et le rapport le dit |
| La synthèse | Pas de rapport : la réunion s'arrête sans proposer d'entreprise de secours |

## Ce qui est gardé sur le PC

| Fichier | Contenu | Durée |
|---|---|---|
| `data/signaux/AAAA-MM-JJ.jsonl` | Informations collectées ce jour-là, sans doublon | 60 jours |
| `data/signaux/totaux.json` | Nombre d'informations par thème et par jour effacé | Sans limite |
| `data/cache/investisseurs.json` | Dernière liste d'achats de dirigeants | Remplacée quand une collecte trouve au moins une ligne, utilisée 7 jours |
| `data/reunions/<id>/` | Rapport complet et discussion | Jusqu'à la suppression de la discussion dans la page |

Rien de tout cela n'est envoyé sur GitHub.

## Mesures

Quatre recherches larges ont été faites le 25 décembre 2026 avec les modèles par défaut :

| Essai | Durée | Tokens lus | Sources de métier |
|---|---|---|---|
| Réunion complète, partie Radar | 225 s | 300 213 | Non |
| Après les corrections du contrôle | 249 s | 287 870 | Non |
| Avec les sources de métier | 259 s | 305 670 | Oui |
| Version fusionnée dans `main` | 311 s | 411 636 | Oui |

Deux IA ont noté les idées du premier et du troisième essai, sans voir la note de l'autre :

| Note sur 10 | Codex avant | Codex après | Gemini avant | Gemini après |
|---|---|---|---|---|
| Potentiel global | 6 | 6,5 | 5 | 5 |
| Originalité, en moyenne | 4,6 | 5,8 | 4,4 | 5,1 |

Un seul essai par version ne suffit pas à prouver un progrès. Ces notes jugent l'intérêt des idées, pas l'argent qu'elles rapporteraient. Le quatrième essai n'a pas été noté. Il a servi à vérifier la consigne sur les achats de dirigeants sans raison connue : ils apparaissent bien comme une question ouverte dans la conclusion, et dans aucun lien.

## Lancer une partie à la main

```powershell
# Collecte du monde, sans IA et sans rien garder
uv run -m backend.outils.collecte --lignes --sans-archive

# Achats de dirigeants, sans IA
uv run -m backend.outils.investisseurs
```

La recherche complète se lance depuis la page. `uv run -m backend.radar "votre question"` lance la version ciblée, décrite dans [ARCHITECTURE.md](ARCHITECTURE.md#radar--recherche-dinformations).

## Où se trouve le code

| Fichier | Rôle |
|---|---|
| `backend/chasse.py` | Lance Radar, puis filtre les entreprises et organise le débat |
| `backend/outils/collecte.py` | Étapes 1 et 2, archive et nettoyage |
| `backend/outils/investisseurs.py` | Achats de dirigeants |
| `backend/radar.py` | Étapes 3 à 7 et consignes des IA |
| `backend/outils/reperes.py` | Étape 8 et cours des marchés |
| `backend/suite.py` | Questions posées après le rapport |

## Ce qui manque encore

- Le rapport entier transmis aux équipes et au Boss dans tous les cas, même s'il ne reste qu'une entreprise.
- Un avertissement quand la liste des achats de dirigeants est incomplète.
- Les grands investisseurs, les élus et l'historique de chaque acheteur ([#47](https://github.com/MonsieurNikko/Opportunity-Chasing/issues/47)).
- La mémoire d'une recherche à l'autre ([#40](https://github.com/MonsieurNikko/Opportunity-Chasing/issues/40)).
- Une mesure sur plusieurs essais, puis la comparaison des prévisions avec ce qui s'est vraiment passé.
- Un Boss qui parle en premier, distribue le travail et peut contredire Radar ([#44](https://github.com/MonsieurNikko/Opportunity-Chasing/issues/44)).
