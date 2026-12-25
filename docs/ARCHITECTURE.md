# Architecture

Le front-end affiche la salle en 3D et rejoue un fichier d'événements. Le back-end orchestre une réunion, interroge les outils de collecte et les IA en sous-processus, applique les règles de vote en Python pur et écrit ce journal.

```mermaid
flowchart LR
    F["frontend/<br/>index.html, app.js, salle.js"] <-->|"GET /etat, POST /lancer, /suite, /reglages"| S["backend/serveur.py"]
    S -->|"python -m backend.reunion"| R["backend/reunion.py"]
    R --> G["backend/regles.py"]
    R --> E["backend/explication.py"]
    R --> RP["backend/reponse.py"]
    R --> J["backend/journal.py"]
    S --> J
    J <-->|"evenements.jsonl"| D[("data/reunions/")]
    R --> P["backend/processus.py"]
    R --> IA["backend/ia/"]
    IA --> Q["qwen.py"]
    T["reglages.toml"] --> RG["backend/reglages.py"]
    RG --> IA
    L["frontend/langues/<br/>fr.json, en.json"] --> F
    L --> TX["backend/textes.py"]
    TX --> J
    IA --> CL["claude.py"]
    IA --> AR["agent_run.py"]
    CL --> P
    AR --> P
    P --> O["backend/outils/<br/>marche, veille, carnet, prevision, disponible"]
    C["backend/chemins.py"] -.-> S
    C -.-> R
    C -.-> J
    C -.-> P
    C -.-> O
```

## Rôle des dossiers

- `frontend/` : page statique, feuilles de style, scène 3D Three.js (`salle.js`), lecteur d'événements (`app.js`) et scénario de démonstration (`demo.jsonl` et sa traduction `demo.en.jsonl`). Aucun framework, aucune étape de build, aucune règle métier.
- `backend/` : serveur HTTP local (`serveur.py`), déroulement de la réunion et consignes (`reunion.py`), règles pures de vote et d'extraction JSON (`regles.py`), lecture et écriture du journal (`journal.py`), lancement et arrêt des sous-processus (`processus.py`), constantes de chemins (`chemins.py`), lecture et contrôle de `reglages.toml` (`reglages.py`), phrases fixes dans la langue choisie (`textes.py`), appel de Radar et choix d'une de ses entreprises (`chasse.py`), explication du verdict en mots simples avec contrôle des phrases d'IA (`explication.py`), réponse sans vote aux questions qui ne demandent pas d'acheter (`reponse.py`).
- `backend/ia/` : essai des IA de l'équipe dans l'ordre de `reglages.toml` (`__init__.py`), plus un module par moteur (`qwen.py`, `claude.py`, `agent_run.py`). Chaque adaptateur expose la même fonction `repondre`.
- `backend/outils/` : scripts de collecte et de suivi (`marche.py`, `veille.py`, `collecte.py`, `investisseurs.py`, `carnet.py`, `moniteur.py`, `disponible.py`) lancés avec `python -m backend.outils.<nom>`, ainsi que `prevision.py`, script PEP 723 autonome lancé avec `uv run --script` pour isoler `torch` et les modèles.
- `tests/` : suite hors ligne `pytest` et script `generer_demo.py` qui produit `frontend/demo.jsonl` et `demo.en.jsonl` avec les vraies règles de vote.
- `data/` : données locales ignorées par Git (journaux de réunions, `signaux/` pour les informations collectées, gardées 60 jours, `carnet.jsonl`, `evaluation_modeles.json`, `moniteur.html`, caches et dépôts externes).
- `docs/` : documentation d'architecture et conventions de suivi pour les agents.

## Contrat du journal

`backend/journal.py` est l'unique pont de données entre une réunion et l'interface. Il écrit `data/reunions/<id>/evenements.jsonl` en ajout seul, une ligne JSON par événement. `GET /etat?id=<id>&depuis=<n>` renvoie les lignes complètes depuis l'indice demandé. `frontend/demo.jsonl` suit le même format.

Chaque ligne contient `n` (entier à partir de 1), `t` (secondes), `type`, `acteur` (identifiant d'équipe ou `null`) et `texte`, complétés selon le type. Une phrase fixe porte aussi `code` et `params` : la page affiche alors la phrase de ce code dans sa langue. Les phrases écrites par les IA n'ont que `texte`.

`frontend/lecture.js` vérifie, ordonne et déduplique les événements. La page avance dans le fichier d’après le nombre de lignes reçues, y compris les lignes écartées. Au rechargement, elle reprend la réunion active ou celle suivie dans l’onglet et applique le premier lot sans animation.

`node --test tests/lecture.test.mjs tests/page.test.mjs` teste le tri, les montants et la page avec des réponses simulées. Utilise Node.js 22 ou plus récent.

| Type | Émetteur | Champs supplémentaires | Effet dans `frontend/app.js` |
|---|---|---|---|
| `debut` | `null` | `montant`, `devise` (devise du compte, absente = EUR), `demo` (optionnel) | Affiche la question au mur et le nom des équipes |
| `travaille` | équipe ou `decideur` | aucun | Allume l'écran du poste et anime le personnage |
| `appel` | équipe ou `decideur` | `etape` (tri, debat, avis, vote, explication), `ia`, `ok`, `duree` en secondes, `entree` et `sortie` en tokens (`null` si inconnus) | Ajoute une ligne dans « Voir le détail » pour chaque essai, y compris les échecs avant un relais |
| `repos` | équipe ou `decideur` | aucun | Arrête la frappe clavier de l'équipe |
| `panne` | équipe ou `decideur` | aucun | Passe l'écran en rouge et note l'erreur |
| `absent` | équipe | aucun | Indique que l'équipe n'a pas de mise ou de vote, ou qu'elle n'est pas appelée (`pas_besoin`, `rien_a_calculer`) |
| `sujet` | `decideur` | `ticker`, `montant` | Annonce le symbole retenu pour la réunion |
| `entreprise` | `quant` ou `controle` | `ticker`, `prix`, `devise`, `courbe` | Affiche le nom, le prix et la courbe de six mois au mur |
| `radar` | `veille` | `sources` (celles de la réponse directe), `faits` (liste de `{titre, passe, texte, futur, effets, preuve, sources, correction}`, sans la réponse directe), `avis`, `monde` (`{domaine, texte, sources}`), `relations` (`{titre, mecanisme, prevision, touches, statut, sources}`), `investisseurs`, `corrections` (`{sujet, texte, sources}`), `signaux`, `pistes` (zéro à cinq `{entreprise, ticker, cause, pourquoi, risque, date, evenement, sources, chiffres, correction}`), `limites` ; `preuve` (celle de la réponse directe) ; `texte` porte la réponse directe | Affiche le rapport de Radar dès qu'il est prêt, sans attendre le vote |
| `parole` | toute équipe | `cible` (optionnel, équipe à qui elle répond pendant un débat) | Affiche une bulle de parole temporaire |
| `avis` | `quant`, `veille`, `controle` | `position`, `confiance` | Affiche la thèse initiale de l'équipe |
| `vote` | votant | `vote` (`oui` ou `non`), `cible` (optionnel, équipe à qui il répond) | Fait lever la pancarte OUI ou NON et relie les deux équipes |
| `verdict` | `decideur` | `verdict`, `nom`, `ticker`, `prix`, `devise`, `mise_eur`, `perte_max_eur`, `montant_donne`, `stop_prix`, `votes`, `risque`, `evenement`, `sortie`, `liens`, `disponible` (optionnel : `{statut, date}`, `statut` valant `oui`, `introuvable`, `inconnu` ou `courtier` ; ce dernier porte `courtier` au lieu de `date`), `explication` (optionnel : liste de `{cle, texte, sources: [{titre, url}]}` dans l'ordre `decision`, `comparaison` (question ouverte seulement), `entreprise`, `pourquoi`, `risque`, `argent`, `agir` ; `url` absente pour un vote ou un calcul) | Le Boss se lève et explique chaque étape au rythme du lecteur. Sans `explication`, la page tire les étapes des autres champs. Avec `disponible`, le panneau dit si le titre est dans la liste de Trade Republic |
| `reponse` | `decideur` | `genre` (`definition`, `marche`, `montant`, `hors_sujet`, `aucun_titre` quand aucun titre trouvé n'est dans la liste de Trade Republic), `explication` : liste de `{cle, texte, sources}`, `cle` valant `reponse` ou `a_savoir` | Le Boss se lève et répond. Titre « Réponse du Boss » ou « Hors sujet », ni décision ni mise. Le dernier `a_savoir` (pas un conseil d'achat) reste affiché |
| `fin` | `null` | aucun | Remet la salle au repos et réactive les boutons. À la question suivante, le Boss retourne s'asseoir et les équipes restent en place |

## Radar — Recherche d’informations

La salle appelle Radar pour une question sans entreprise nommée (voir « Question ouverte »). Une question large, comme « J'investis dans quoi ? », suit le parcours détaillé dans [RADAR.md](RADAR.md). Cette section décrit la recherche ciblée, utilisée quand la question porte sur un sujet précis.

Il se lance aussi seul en ligne de commande. Python automatise la collecte et prépare les sources. Les modèles évaluent ce qui manque et rédigent le résumé.

```powershell
python -m backend.radar --collecte-seule
python -m backend.radar "Quelles annonces concernent les fabricants de puces ?"
```

La première commande ne consomme aucun token. La seconde lance aussi la collecte si nécessaire. Python conserve les signaux publics, leurs liens et les extraits RSS pendant 15 minutes dans `data/cache/radar.json`. Il regroupe les titres repris et sélectionne les sujets pertinents. Si les flux généraux couvrent mal la question, il interroge le flux de recherche Bing News, avec Google News en secours. Il choisit jusqu'à six documents à lire directement en HTTPS public, avec une limite de 2 Mo par document et 15 secondes pour cette phase. Le parseur extrait le texte des pages HTML ou de quatre pages de PDF textuel au maximum. Il conserve les liens, privilégie les passages pertinents et transmet jusqu'à 12 extraits, 20 événements et 10 signaux communautaires. Les titres et tendances restent des pistes à vérifier. Les pages intégrales ne sont pas archivées.

La collecte des annonces monétaires utilise le [flux officiel de la Fed](https://www.federalreserve.gov/feeds/feeds.htm). Les communiqués peuvent dater de 45 jours pour rester utiles entre deux décisions. Le [calendrier du FOMC](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm) et le [calendrier du BEA](https://www.bea.gov/news/schedule/full) fournissent les dates programmées des réunions et des publications économiques sur les 90 prochains jours. Pour une question mondiale, trois recherches RSS couvrent la BCE, la Banque du Japon et l'inflation américaine. Le dossier contient jusqu'à 14 sujets répartis entre les thèmes, 8 échéances macroéconomiques et les extraits retenus. Les calendriers d'essais cliniques et les signaux communautaires restent disponibles pour les questions ciblées. Les téléchargements directs sont limités à 8 secondes pour les questions mondiales. Pour ces mêmes questions, `backend/outils/reperes.py` ajoute les cours récents de douze repères (pétrole, or, indices, taux à 10 ans, changes, bitcoin) et les cinq actions américaines les plus échangées, lus via yfinance sans IA et datés.

Le modèle principal de `equipes.veille` évalue le dossier. Si un fait important manque ou si la collecte est vide, le modèle de relais (à défaut, le principal) effectue une recherche ciblée de 120 secondes au maximum. Radar vérifie la provenance des liens dans les résultats de WebSearch. Le modèle principal reprend la synthèse si la recherche apporte des éléments nouveaux. Il peut aussi mener un second complément si une lacune importante persiste. Le budget se règle avec `--complements` (0 à 3, 2 par défaut). Les lacunes restantes figurent dans les limites du résumé.

Le résultat JSON contient les faits, les liens, les limites et les compteurs disponibles par appel. Il contient aussi `pistes` : zéro à cinq entreprises cotées à regarder, chacune avec ses sources, sans ordre d'achat ni de vente. Python vérifie ensuite chaque symbole sur Yahoo (`reperes.completer`) : il retire les fonds et les symboles d'une autre entreprise, et ajoute prix, devise, multiple et prochains résultats. Avec le budget par défaut, un rapport complet demande un seul appel et une question complexe peut en demander jusqu'à cinq.

L'option expérimentale `--synthese-web` permet au modèle principal de consulter les sources manquantes et de rendre le résumé dans le même appel. Elle réduit les relectures du dossier. Avec cette option, `--complements 0` coupe l'accès web pendant la synthèse et toute autre valeur l'autorise dans la limite de durée de cet appel. Les liens web doivent figurer dans la trace de recherche.

Le script `tests/mesurer_radar.py` mesure la collecte, la préparation, le pic mémoire du processus Python, la durée de recherche et les tokens. Pour l'essai avec Codex en mode standard, lancer `python tests/mesurer_radar.py "Micron et les mémoires pour IA" --dossier data/evaluation_radar/essai --synthese-web`. L'option `--sans-ia` mesure la collecte et l'extraction sans modèle, `--froid` force une collecte neuve. Le script sauvegarde les mesures avant chaque appel au modèle. Une interruption de quota permet de reprendre avec `--collecte-existante` et, si disponible, `--temoin-existant`. La commande `python tests/juger_radar.py data/evaluation_radar/essai` soumet les deux rapports à des juges indépendants. Comparer les résultats à couverture et fidélité des sources égales. Les mesures de la collecte figurent dans `collecte` et celles des modèles dans `appels`. Le 24 décembre 2026, la synthèse avec web a partagé les deux voix des juges sur une recherche ciblée de Micron avec moins de tokens hors cache. Les deux juges ont préféré la recherche ordinaire sur la question mondiale. La collecte mondiale suivante a réduit le volume du dossier et ajouté des sources macroéconomiques. Sa synthèse reste à évaluer après le retour du quota.

## Tri des questions

`Reunion.comprendre` demande à l'IA, en un seul appel, le titre, le montant et un `type`. `regles.type_question` décide du type final : dans le doute, ou avec des mots d'achat ou de vente, c'est `achat`. La table `regles.EQUIPES_PAR_TYPE` fixe les équipes appelées : toutes pour `achat` (réunion complète avec vote), aucune pour `definition` (Boss seul) et `hors_sujet`, Radar et Alpha pour `marche`, Vault et Veto pour `montant`. Hors `achat`, `backend/reponse.py` écrit `reponse.json`, sans avis, vote, verdict ni carnet. `tests/mesurer_tri.py`, à lancer à la main, mesure les erreurs du vrai tri sur `tests/questions_tri.json`.

## Question ouverte

Sans entreprise nommée, `backend/chasse.py` prépare le choix avant les avis :

1. Radar reçoit la question telle quelle et mène sa recherche : environ 4 minutes et cinq appels pour une question large, un seul appel avec le web pour un sujet précis. Son rapport part aussitôt vers la page (événement `radar`) et dans `radar.json`. En panne ou sans piste, la réunion s'arrête avec un message : aucune entreprise de secours n'est proposée. Pour une question de type `marche`, ce rapport est la réponse et la réunion s'arrête là, sans vote.
2. Pour chaque piste, quatre à la fois : courtier, prix et historique, santé financière. `regles.motif_rejet` écarte un titre introuvable chez le courtier, un fonds, un prix absent ou périmé, moins de 100 000 € échangés par jour, ou moins de 6 mois de trésorerie. Une entreprise au statut inconnu chez le courtier est aussi écartée si une autre est vérifiée.
3. Alpha, Radar et Veto débattent en deux tours : chacun défend une piste et attaque les autres, puis répond et choisit. Deux voix suffisent (`regles.compter_choix`). Sans majorité ou en cas de pannes, le Boss tranche.
4. Les équipes étudient cette seule entreprise et votent. Un « non » ne fait jamais essayer la suivante : chercher jusqu'à obtenir un « oui » fausserait le résultat.

`verdict` et `reponse` portent alors `etudiees` : liste de `{ticker, nom, raison}`. Une raison d'IA dont un chiffre n'est pas dans les données lues est remplacée par une phrase fixe. `comparaison.json` garde les fiches et les recherches. Le travail de Radar est donné aux équipes hors du dossier, car il ne prouve aucun chiffre. Si le Boss tombe en panne, le titre retenu est celui qui a le moins d'alertes, puis le meilleur passé. Le tri automatique (`marche scan`) tourne en parallèle uniquement pour le carnet, qui compare plus tard son premier titre au choix de la réunion.

### Continuer avec Radar

Sous le rapport, un champ permet de poser des questions de suite. `backend/suite.py` ouvre une petite session Claude avec le rapport fini, puis la rouvre à chaque question (`claude --resume`). La session de recherche n'est pas rouverte, car elle contient plus de 300 000 tokens de pages web. Les échanges restent dans `suite.json`, à côté de `radar.json`. Si la session a été effacée, la discussion repart du rapport et de ces échanges.

Radar utilise ici son IA de relais et ne cherche sur le web que si le rapport ne suffit pas. Mesuré le 25 décembre 2026 : environ 4 secondes et 11 000 tokens lus sans web, 15 secondes et 27 000 tokens avec web. Un lien s'affiche seulement s'il vient du rapport, d'un échange précédent ou d'une recherche faite pour la réponse.

L'accueil liste les réunions où Radar a rendu un rapport (`GET /discussions`, 30 au plus). Ouvrir une ligne affiche tout de suite le rapport et les échanges, sans rejouer la réunion. La page nomme le modèle de la recherche et celui de chaque réponse. Supprimer une ligne efface tout le dossier de la réunion, après confirmation (`POST /supprimer`).

### Mesurer la stabilité

`tests/stabilite_radar.py` pose plusieurs fois la même question avec les mêmes nouvelles et compte les entreprises communes. Chaque essai est une recherche complète.

```powershell
python tests/stabilite_radar.py "J'investis dans quoi ?" --essais 3 --dossier data/evaluation_radar/essai
```

## Débat avant le vote

Après les trois avis, chaque équipe répond à une critique et peut changer de position (`debat.json`). Ces réponses sont données à tous avant le vote, mais seul le vote compte. Une réponse en panne n'arrête rien.

## Disponibilité chez Trade Republic

La liste n'est consultée que si `courtier` vaut « Trade Republic ». Sinon : aucune recherche, aucun blocage, statut `courtier`, et la page dit de vérifier chez son courtier.

`backend/outils/disponible.py` lit la [liste publique des titres](https://assets.traderepublic.com/assets/files/FR/Instrument_Universe_FR_fr.pdf), sans compte. Il la télécharge au plus une fois par jour et garde les couples ISIN et nom dans `data/cache/trade_republic.json`. Si le téléchargement échoue, l'ancienne liste sert tant qu'elle a moins de 14 jours, avec sa date. La date affichée est celle du téléchargement.

`oui` : le nom est identique (formes juridiques, « (A) » et « (ADR) » ignorés), ou un des 6 ISIN au nom proche rend le symbole demandé dans la recherche Yahoo. `introuvable` : la liste est lue et aucun des deux cas. `inconnu` : liste, nom ou recherche en panne, et les cryptos.

Sans titre nommé, chaque entreprise comparée est vérifiée : `introuvable` est écartée, et `inconnu` aussi dès qu'une autre est à `oui`. Avec un titre nommé, `introuvable` n'arrête pas la réunion et ne change pas les votes.

Limites : `introuvable` n'est pas une preuve. Un titre nommé autrement dans la liste (TSMC par exemple) ou dont Yahoo ne rend pas le symbole (autre place de cotation) peut être manqué. Un nom identique suffit, sans contrôle de la classe d'actions. La liste ne dit pas si un ordre passe au moment voulu.

## Événements du monde en direct

`backend/outils/veille.py` ajoute la clé `monde` à chaque appel `news` (avec ou sans ticker) : en parallèle des flux habituels avec un ticker, à la suite sans ticker, car les flux de conflits sont alors déjà lus. Chaque source est lue avec un délai de 10 s (15 s pour l'ensemble). Une ligne mal formée est écartée sans perdre le reste de la source ; une source en panne va dans `sources_en_erreur` ; si tout échoue, `monde` vaut `{}` et la réunion continue. Seules les URL `http`/`https` (sans identifiants, bornées à 2000 caractères) passent, et les textes externes sont bornés à 300 caractères.

Les six thèmes retiennent au plus 6 événements, classés par gravité puis par date : conflits (flux `full/crisis` et `full/middleeast` du catalogue World Monitor, repli BBC World), cyber (The Record, DataBreaches), séismes (USGS), catastrophes (GDACS), perturbations de ports (IMF PortWatch) et incidents maritimes (UKMTO, Crown copyright, Open Government Licence v3.0). Aucun code de World Monitor (AGPL) n'est copié ni exécuté.

Les consignes demandent d'ignorer tout événement sans lien direct expliqué. Dans les prompts, les avis et votes utilisent les noms affichés dans `frontend/langues/` (Alpha, Radar, Veto, Boss, Vault, Oracle).

## Contrat du carnet

`data/carnet.jsonl` est en ajout seul : une ligne par conseil, jamais modifiée. Champs de base : `date`, `ticker`, `verdict`, `confiance`, `raison`, `montant`, `sortie`, `prix`, `devise`, `date_prix`, `monde_prix`. Une réunion ajoute les champs suivants par l'option `--reunion=<JSON>`. Les anciennes lignes ne les ont pas et restent lisibles.

| Champ | Contenu |
|---|---|
| `candidats` | Liste `{rang, ticker, devise}` du scan, ou `null` si le titre a été demandé par son nom |
| `premier` | Ticker que le tri automatique aurait pris seul (rang 1), ou `null` |
| `retenu` | Ticker retenu par la réunion |
| `votes` | `oui`, `non` ou `absent` pour chaque équipe |
| `evenement` | `{texte, type, date, source, appris_le}` ou `null`. Radar donne `type` dans une liste fixe et `date` seulement si le jour exact est publié ; sinon `null` |
| `essais` | Anciennes lignes : tickers des essais cliniques vus pendant la recherche. `null` depuis que Radar propose les entreprises |

`score` calcule sans rien écrire : `bilan.reunions` et `bilan.equipes` (contre le premier du tri, règle en tête de `carnet.py`, aucune conclusion sous 30 cas, puis « indecis » si l'écart peut venir du hasard), le détail par conseil dans `contre_tri` (rendement net du titre retenu et du premier du tri), et `suite_evenement` (rendement à 5 et 21 séances après la date de l'événement, ou après le jour où on l'a appris s'il était déjà passé).

## Langue et devise

Les consignes données aux IA restent en français. Une phrase commune (`textes.consigne_langue`) demande que les textes destinés à l'utilisateur soient dans la langue choisie. Les clés JSON et les codes (`acheter`, `attendre`, `eviter`, `oui`, `non`, types de question) ne changent jamais : le verdict est le même dans toutes les langues. Un fichier de langue absent ou abîmé ramène la page et le serveur au français, avec un message.

`devise` change l'affichage et les consignes, pas le calcul : la mise est une proportion du montant, et les champs `*_eur` gardent leur nom. Une réunion écrit sa devise dans `debut` et se relit avec elle. Restent en euros : les seuils de liquidité internes, `prix_eur`, `volume_moyen_eur` et le bilan du carnet, qui suppose des montants en euros. Les frais par défaut valent 1 unité de la devise par ordre.

## Comment étendre le projet

### Changer l'IA d'une équipe

Dans la page, bouton « Réglages ». Ou modifier `ia` et `relais` dans `reglages.toml`. Aucun code à toucher. Pour proposer un modèle de plus dans la page : l'ajouter à `PROPOSEES` (`backend/reglages.py`) et lui donner un nom dans `ias` de chaque fichier de `frontend/langues/`.

### Ajouter une langue

Copier `frontend/langues/en.json` sous un nom à deux lettres (`es.json`), traduire les valeurs sans toucher aux clés ni aux mots entre accolades. `nom` est le nom de la langue : il s'affiche dans « Réglages » et il est donné aux IA. `page.decimale` et `page.format_argent` règlent l'écriture des montants. La langue apparaît alors dans la page, sans changer le code. Les tests signalent toute clé manquante, en trop, vide ou aux paramètres différents.

Limites : le contrôle des phrases d'IA (`explication.py`) et le tri des questions (`regles.py`) ne connaissent les mots que du français et de l'anglais. La démo d'une nouvelle langue s'ajoute dans `tests/generer_demo.py`, sinon elle reste en français.

### Ajouter une équipe

Ajouter sa consigne dans `ROLES` (`backend/reunion.py`), son étape dans `Reunion.tenir`, ses IA permises dans `PERMISES` (`backend/reglages.py`), son bloc dans `reglages.toml`, son nom dans chaque fichier de `frontend/langues/`, et sa place autour de la table dans `EQUIPES` (`frontend/salle.js`, avec un dessin d'écran dans `dessins`). Si son vote est obligatoire pour acheter, ajouter sa clé à `VOTANTS` dans `backend/regles.py`, puis régénérer la démo avec `python tests/generer_demo.py`.

### Ajouter une IA

Créer `backend/ia/<nom>.py` avec la fonction `repondre(prompt, *, usage=None, outils="", agent="", modele="", delai=420) -> str`, qui lève une exception en cas de panne. Si le moteur donne ses compteurs, les copier dans le dictionnaire `usage` sous les clés `input_tokens` et `output_tokens`, même en cas d'échec. L'ajouter à `ADAPTATEURS` (`backend/ia/__init__.py`) et à `PERMISES` (`backend/reglages.py`) pour les équipes qui y ont droit. Radar lit des pages web : ne lui donner qu'une IA sans accès aux fichiers du PC.

### Ajouter un outil

Créer `backend/outils/<nom>.py` exécutable via `python -m backend.outils.<nom>` et écrivant un seul objet JSON `{"ok": true, ...}` (ou `{"ok": false, "erreur": "..."}` avec code de sortie 1) sur `stdout`. Importer tout chemin de fichier depuis `backend/chemins.py`. Appeler l'outil depuis `Reunion` avec `self.script("<nom>", *args)` et ajouter ses tests hors ligne dans `tests/`.

## Ce qui protège le PC

**Accès réseau.** Par défaut, `serveur.py` écoute seulement sur `127.0.0.1`. L'argument `--telephone` ajoute une seconde écoute sur l'adresse privée de ce PC, jamais sur `0.0.0.0` ni sur une adresse publique. Un client qui ne vient pas de la boucle locale (jugé sur son adresse, pas sur `Host`) n'obtient que la page `code.html`, la feuille de style, la police et l'icône. `POST /code` échange un code à 8 chiffres (usage unique, 5 minutes, 5 erreurs en tout) contre un cookie `HttpOnly`, `SameSite=Strict`, valable jusqu'à l'arrêt du serveur. `Host`, `Origin` et `X-Jeton` restent vérifiés (sauf `X-Jeton` pour `/code`). Le trafic est en HTTP non chiffré : réseau de confiance seulement.

**Arrêt des programmes.** Chaque programme lancé entre dans un groupe Windows (Job Object) avant de démarrer. Un arrêt, un délai dépassé ou la fin du programme termine tout le groupe. Si le serveur est tué ou sa fenêtre fermée, Windows ferme les groupes lui-même. Hors Windows, un arrêt termine le groupe, mais la mort brutale du serveur peut laisser des programmes en marche.

**Textes venus d'internet.** Dans les consignes, la question, les news et les avis sont du JSON où `<` est écrit `\u003c` : un texte ne peut pas fermer la balise qui l'entoure. Il peut encore essayer d'influencer une IA avec des mots. Les règles de vote et les montants restent calculés par Python.

**Accès aux fichiers.**

| IA | Ce qu'elle peut lire |
|---|---|
| Claude | Aucun fichier : ses outils sont coupés, sauf la recherche web de Radar |
| Qwen | Aucun fichier : elle reçoit seulement du texte |
| Antigravity, Copilot | Lancées par `agent-run --ro` dans un dossier temporaire qui ne contient que la consigne |

Pour la dernière ligne, le dossier vide n'est pas une prison. `--ro` demande la lecture seule. Nous n'avons pas vérifié qu'il empêche de lire ailleurs, donc il faut supposer que non : une IA trompée par une news pourrait ouvrir un fichier dont elle connaît le chemin complet. Pour fermer cet accès, choisir `qwen` ou `claude` dans `reglages.toml`.
