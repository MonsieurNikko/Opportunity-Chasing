# Contrat des modules

But : repérer tôt des paris sur des entreprises (petites capitalisations, biotech, tech) et sur les cryptos, puis noter si les conseils étaient bons. Utilisateur particulier débutant, petits montants, courtier européen à 1 € par ordre. Conseils seulement : aucun ordre, aucun identifiant de courtier.

Règles communes
- Python 3.13, `uv run -m backend.outils.X ...`, dépendances : pandas, yfinance, pypdf, bibliothèque standard. Rien d'autre.
- Chaque commande écrit UN objet JSON UTF-8 sur stdout (`sys.stdout.reconfigure(encoding="utf-8")`), avertissements sur stderr. Aucun NaN/Infinity : `null`.
- Échec : `{"ok": false, "erreur": "..."}` et code 1. Jamais de valeur inventée ni de repli silencieux.
- Une source en panne n'arrête pas les autres : elle est listée dans `sources_en_erreur`.
- Pourcentages en points (12.5 = 12,5 %). Dates ISO 8601. Timeouts réseau de 20 s maximum.
- Fonctions de calcul pures, séparées du réseau, testées hors ligne avec pytest.
- Code minimal : pas de classe, d'option ou d'abstraction non demandée.
- Aucune donnée personnelle envoyée (User-Agent générique).

## backend/outils/marche.py
- `snapshot TICKER [--montant M]` -> ok, ticker, nom, type, secteur, devise, prix, date_prix, age_jours, perime (plus de 4 jours calendaires), prix_eur, capitalisation, rendement_1m_pct, rendement_3m_pct, rendement_12m_pct, volatilite_annuelle_pct, drawdown_max_1a_pct (négatif), atr14_pct, volume_ratio (dernier volume / moyenne des 20 séances précédentes), volume_moyen_eur (montant échangé moyen par jour sur 20 séances), ecart_plus_haut_52s_pct, prochains_resultats, alertes (liste de phrases en français).
  `objectif_2x` : objectif_prix (gain de 2 fois la perte au stop de 2,5 ATR ; avec `--montant`, frais compris des deux côtés, sinon hors frais), frais_compris, hausse_necessaire_pct, resultat_moyen_passe_pct (moyenne des achats passés, sortie à l'objectif, au stop ou après 3 mois), delai et passe_2_ans (part des achats passés où l'objectif, le stop ou aucun des deux a été touché en premier dans les 3 mois). Même jour : le stop compte. Moins de 120 achats simulés : `passe_2_ans` vaut null. Aucun effet sur les règles du vote.
  Crypto = 365 jours par an, actions = 252. Conversion via le taux Yahoo du jour ; GBp = pence.
- `scan [--limite 10]` -> ok, date, candidats[], sources_en_erreur[]. Candidat : ticker, nom, secteur, devise, prix, capitalisation, volume_ratio, rendement_1m_pct, score, raisons[], alertes[].
  Univers : screeners Yahoo + requêtes EquityQuery (santé et tech, US et Europe). Filtres : capitalisation 100 M à 20 Md, prix >= 1, assez liquide. Le score favorise un volume anormal SANS hausse déjà faite (malus si plus de 25 % sur 1 mois). Formule simple, documentée, visible dans `raisons`.
- `mise MONTANT TICKER [--frais 1]` -> mise_eur, frais_aller_retour_eur, frais_pct, stop_prix, stop_pct, perte_au_stop_eur, perte_max_eur, alertes[].
  Stop à 2,5 ATR sous le prix. Perte au stop, frais compris, plafonnée à 20 % du montant : réduire la mise sinon. perte_max_eur = mise + frais. Alertes : frais au-dessus de 2 %, un stop ne protège pas d'un saut de prix. Refuser montant <= 0 et prix périmé.
- `backtest` -> règle : volume_ratio > 2, clôture au-dessus de la moyenne 50 jours, hausse 1 mois < 25 %. Signal à la clôture, achat à l'ouverture SUIVANTE, vente 21 séances après, frais compris. 10 ans, liste fixe d'environ 30 actions US et Europe (inclure des perdantes). Sortie : nb_trades, rendement_moyen_pct, rendement_median_pct, taux_gagnants_pct, pire_trade_pct, moyenne de l'ETF Monde (IWDA.AS) sur les MÊMES périodes, ecart_moyen_pct, limites[] (biais du survivant ; teste seulement cette règle, pas les agents).

## backend/outils/veille.py
- `news [TICKER]` -> ok, date, articles[], sources_en_erreur[]. Article : titre, source, url, date, theme. Moins de 3 jours, dédoublonnés, les plus récents d'abord, 60 maximum.
  Sans ticker : flux RSS par thème (géopolitique, biotech/FDA, puces/IA, énergie, défense, crypto, marchés). Avec ticker : Google News RSS + yfinance news.
- `essais [--jours 120]` -> ok, essais[] : nct_id, titre, sponsor, phase, fin_prevue, url, ticker (ou null). ClinicalTrials.gov v2, phase 3, sponsor industriel, fin principale prévue entre aujourd'hui et N jours. Ticker cherché via yf.Search, null si le nom ne correspond pas clairement.

## backend/outils/disponible.py
- `TICKER [--nom NOM]` -> ok, statut (`oui` | `introuvable` | `inconnu`), ticker, nom (dans la liste), isin, date (de la liste), url. Liste publique des titres de Trade Republic (PDF), sans compte ni ordre. Détails dans docs/ARCHITECTURE.md.

## backend/outils/carnet.py (data/carnet.jsonl, une ligne par conseil, ajout seul)
- `log TICKER VERDICT --confiance 0-100 --raison TEXTE [--montant X] [--sortie TEXTE]` ; VERDICT = acheter|attendre|eviter. Le prix vient de `marche.snapshot`, jamais d'un argument. Un `acheter` sur prix périmé est refusé. Enregistre aussi le prix d'IWDA.AS.
- `score` -> pour chaque conseil, à 7, 30 et 90 jours : rendement_pct en EUR, monde_pct, ecart_pct, bon (true/false/null si pas encore échu). Entrée = première ouverture APRÈS le conseil, historique ajusté relu au moment de noter. bon : acheter si écart > 0 ; eviter si écart < 0 ; attendre si écart <= 5. Résumé par verdict et par horizon avec le nombre de cas, et l'avertissement « moins de 30 conseils : aucune conclusion ».

## backend/outils/moniteur.py
- `[--boucle MINUTES]` : écrit data/moniteur.html (statique, français, lisible sur téléphone, clair et sombre, aucun script ni ressource externe) : date de mise à jour, candidats du scan, essais à venir, news par thème, résumé du carnet, sources en erreur. Recharge automatique par meta refresh. Tout texte externe est échappé et seuls les liens http(s) sont acceptés.
- Une erreur garde la dernière page valide et l'affiche sur stderr. Mention visible : « À étudier, ce n'est pas un ordre d'achat ».

# Version 2 : ces points priment sur ce qui précède

## backend/outils/marche.py : scan
- Parcourir TOUT l'univers des requêtes sectorielles par pages (`yf.screen(..., size=250, offset=...)`), pas les 25 premiers par ordre alphabétique. Dédoublonner les cotations multiples d'une même entreprise en gardant la plus liquide.
- Présélection avec les champs déjà présents dans les réponses (volume du jour / volume moyen 3 mois, variation), puis historique téléchargé pour les 400 meilleures au plus.
- Ajouter `couverture` : total_annonce, recus, apres_filtres, historiques_demandes, historiques_recus, ecartes {raison: nombre}. Un historique manquant ou une page en échec apparaît aussi dans `sources_en_erreur`.
- Un candidat doit avoir volume_ratio >= 1.5 et un score > 0. Une liste vide est un résultat valable.
- `snapshot` : n'écarter la dernière séance pour le volume que si sa date est celle du jour ET que la séance est ouverte. Avant l'ouverture, la dernière barre est complète.

## backend/outils/veille.py
- `news` sans ticker lit le catalogue World Monitor cloné dans `data/worldmonitor/shared/news-catalog.server.generated.ts` (JSON après `= `, à lire avec `json.JSONDecoder().raw_decode`, sans exécuter le fichier). Ne pas copier le catalogue dans le dépôt : il est sous AGPL. Catalogue absent : l'indiquer dans `sources_en_erreur` et utiliser la courte liste intégrée.
- Thèmes -> catégories : geopolitique = full/politics, crisis, middleeast ; ia_tech = tech/ai, tech/hardware, full/ai ; science_sante = full/science + recherches Google News biotech/FDA ; energie = energy/energy ; matieres = commodity/critical-minerals, supply-chain ; crypto = finance/crypto ; marches = finance/markets, centralbanks, ipo ; defense = Breaking Defense + recherche Google News.
- Téléchargement en parallèle (16 fils maximum, 2 au plus par domaine), durée totale bornée à 90 s, 2 Mo maximum par flux. Au plus 15 articles par thème, 100 au total. Sortie `couverture` : flux_demandes, flux_ok.
- `news [TICKER]` appelle aussi `monde()`, en parallèle avec un ticker et à la suite sans ticker (10 s par source, 15 s au total) et ajoute la clé `monde` : `{thème: [événements]}` (6 événements au plus par thème, les plus graves puis les plus récents ; champs : `titre`, `date` ISO, `url` http/https bornée à 2000 caractères, `source`, plus `lieu` et `gravite` si connus ; texte externe borné à 300 caractères).
  Thèmes et sources publiques sans clé : `conflits` (`full/crisis` et `full/middleeast` du catalogue World Monitor, au plus 10 flux, repli BBC World, filtrés par mots-clés, moins de 3 jours), `cyber` (The Record et DataBreaches, moins de 3 jours), `seismes` (USGS, magnitude >= 6 ou alerte orange/red, moins de 7 jours), `catastrophes` (GDACS, alerte Orange ou Red et en cours), `ports` (IMF PortWatch, en cours ou finis depuis moins de 30 jours), `navires` (UKMTO, Open Government Licence v3.0, moins de 7 jours). Une ligne mal formée est ignorée sans perdre la source ; si toutes les sources du monde échouent, `monde` vaut `{}` et les news continuent.
- `contrats [--jours 14]` : nouveaux contrats de l'État américain (POST https://api.usaspending.gov/api/v2/search/spending_by_award/, sans clé, types A à D), filtrés sur la date de NOUVEAU contrat et non sur l'activité d'anciens contrats. Champs : entreprise, montant_usd, agence, date, description, url, ticker (ou null).
- `recherche [REQUETE]` : arXiv et Hacker News (https://hn.algolia.com/api/v1/), récents. Champs : titre, source, url, date, score.
- `sante TICKER` : via yfinance, tresorerie, flux_libre_annuel, mois_de_tresorerie (null si le flux est positif ou inconnu), dette, actions_en_circulation, vente_a_decouvert_pct, transactions_dirigeants récentes (achats sur le marché distingués des attributions gratuites), derniers documents SEC (type, date, titre, url).

## backend/outils/moniteur.py
- Ajouter contrats et recherche, ainsi que la couverture du scan et des news.

## backend/outils/prevision.py (environnement séparé, dépendances déclarées dans l'en-tête PEP 723, `uv run --script backend/outils/prevision.py ...`)
- Modèles : Kronos-base (`NeoQuasar/Kronos-base`, code cloné à un commit figé dans `data/kronos`) et Chronos-3-large (`amazon/chronos-3-large`, paquet chronos-forecasting). Poids au format safetensors seulement. GPU, sinon CPU. Les résultats du 23 décembre 2026 concernent les anciens modèles (`chronos-3-base` et `kronos-small`) ; les nouveaux ne sont pas encore évalués et Oracle ne vote pas.
- `prevoir TICKER [--horizon 5|21]` -> par modèle : probabilite_hausse_pct, rendement_median_pct, intervalle 10-90, plus `fiabilite` (copiée du dernier `evaluer` ; sans évaluation : "non évalué" ; si le fichier d'évaluation ne contient pas les modèles courants, erreur claire) et `peut_voter`.
- `evaluer` -> test glissant sur environ 40 titres US et Europe + BTC, dates d'origine non chevauchantes pour chaque horizon, à partir de septembre 2025 (après la publication des poids de Kronos ; pour Chronos-3, signaler que l'indépendance des données d'entraînement n'est pas garantie). Le modèle ne voit que les barres antérieures à l'origine. Comparer à deux repères : « toujours monter » et « même sens que le mois passé ».
  Sortie par modèle et horizon : nb_previsions, nb_dates, precision_sens_pct, precision_toujours_monter_pct, precision_momentum_pct, brier, brier_reference (taux de hausse connu AVANT chaque origine), intervalle de confiance à 95 % de l'écart au meilleur repère par bootstrap sur les DATES (les titres d'une même date sont corrélés). Résultat dans `data/evaluation_modeles.json`.
- `peut_voter` = vrai seulement si la borne basse de cet intervalle est > 0 ET brier < brier_reference. Ne jamais ajuster la période, les titres ou les réglages après avoir vu le résultat.

# Version 3 : ces points priment sur ce qui précède

## backend/reunion.py, regles.py, journal.py, processus.py et ia/
- `uv run -m backend.reunion nouvelle [--montant X]` lit la question sur l'entrée standard (jamais en argument), crée `data/reunions/AAAAMMJJ-HHMMSS/question.json` et lance la réunion. `uv run -m backend.reunion lancer ID` reprend une question déjà écrite par `backend/serveur.py`.
- Une réunion traite un seul candidat, avec un seul tour de débat. Elle enregistre `dossier.json`, `avis.json`, `verdict.json` (ou `reponse.json` pour une question sans achat) et le journal `evenements.jsonl` (une ligne JSON numérotée par événement, ajout seul, gérée par `backend/journal.py`).
- Pendant la recherche d'une opportunité (`chasser`), le Boss peut proposer une entreprise cotée directement exposée à un événement de `monde` en expliquant le lien. Sur un titre nommé, les équipes n'utilisent un événement de `monde` qu'en cas de lien direct et expliqué. Les prompts transmettent les avis et votes sous les noms affichés des équipes (`frontend/langues/`).
- Types d'événements du journal : `debut`, `travaille`, `repos`, `panne`, `parole`, `sujet`, `absent`, `entreprise`, `avis`, `vote`, `verdict`, `reponse`, `fin`.
- Règle du vote manquant et verdict (`backend/regles.py`) : les votants obligatoires sont `quant`, `veille` (Recherche) et `controle`. Une équipe sans avis ne vote pas. Un vote manquant (`null`) sur un votant obligatoire bloque toujours « acheter ». `prevision` vote seulement si au moins un modèle a `peut_voter` et que les modèles validés sont d'accord (oui >= 55 %, non <= 45 %, sinon abstention). Le verdict vaut « eviter » si `controle` et au moins un autre votant votent « non » avec `defaut_grave`, « acheter » si les trois votants obligatoires votent « oui », que `prevision` ne vote pas « non » et que le prix n'est pas périmé, et « attendre » dans tous les autres cas.
- Si le prix et des avis sont présents, `backend/reunion.py` appelle lui-même `python -m backend.outils.carnet log`.

## reglages.toml : langue et compte
- `langue` : deux lettres, un fichier de `frontend/langues`. Fichier absent ou abîmé : français, avec un message.
- `[compte]`, facultatif : `devise` = EUR (défaut), USD, GBP ou CHF ; `courtier` = texte de 40 caractères au plus, « Trade Republic » par défaut, vide possible. Seul « Trade Republic » déclenche `disponible`.
- Les deux se changent dans la page (`POST /reglages`) sans toucher au reste du fichier. La mise reste calculée comme avant ; `mise_eur` et les champs voisins sont dans la devise du compte.

## backend/serveur.py
- `uv run -m backend.serveur` (lancé aussi par `Ouvrir la salle.cmd`) écoute par défaut uniquement sur `127.0.0.1:8765` (avec `--telephone`, aussi sur l'adresse du réseau local, voir docs/ARCHITECTURE.md) (`allow_reuse_address = False`) et sert le dossier `frontend/`. Si le port est déjà occupé par cette application, ouvre simplement le navigateur.
- Une seule réunion à la fois. Routes : `GET /` et fichiers statiques de `frontend/`, `GET /etat?id=...&depuis=N`, `GET /passees`, `POST /lancer`, `POST /arreter`, et `POST /code` avec `--telephone`.
- Sécurité : vérifie l'en-tête `Host` (`127.0.0.1:8765` ou `localhost:8765`, plus l'adresse réseau exacte avec `--telephone`) sur chaque requête. Sur chaque `POST` (sauf `X-Jeton` pour `/code`), vérifie aussi `Origin` (`http://<Host>`) et le jeton secret `X-Jeton` (injecté dans `index.html` au démarrage, comparé à temps constant), avec une taille maximale de 10 000 octets. Envoie `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer` (`same-origin` sur la page du code) et une `Content-Security-Policy` stricte.

# Version 4 : ces points priment sur ce qui précède

Le déroulé complet et ses raisons sont dans [docs/RADAR.md](docs/RADAR.md). Ici, seulement ce que chaque module garantit.

## backend/outils/collecte.py
- `collecter_large(duree=30)` -> `elements`, `sources_en_erreur`, `sources_lues`. Aucune IA. Élément : titre, theme, source, url (HTTPS), date ISO, nature (`nouvelle` | `a_venir` | `pari` | `contrat`). Nouvelles de 14 jours au plus, dates à venir de 400 jours au plus.
- `choisir(elements, maximum=250)` : au plus 36 `a_venir`, 10 `pari`, 4 `contrat`, puis 60 places en priorité pour les thèmes de `TERRAIN` (presse de métier et règles officielles). Le reste va aux autres thèmes, chacun à son tour. Une place vide est redonnée.
- `archiver` : un fichier par jour dans `data/signaux`, chaque nouvelle une seule fois. Après 60 jours, le fichier est effacé et ses totaux par thème passent dans `totaux.json`. Aucun autre fichier n'est touché.

## backend/outils/investisseurs.py
- `collecter(maximum=15, duree=30)` -> `lignes`, `sources_en_erreur`, `date_liste`. Ligne : ticker, entreprise, industrie, personnes, montant_usd, date_operation, date_publique, noms (cinq au plus), url.
- Une ligne exige au moins deux acheteurs différents confirmés par Yahoo Finance sur 45 jours. Seuls comptent les achats payés sur le marché. `personnes` est donc un minimum.
- Source en panne : dernière liste enregistrée si elle a 7 jours au plus, avec sa date. Sinon, liste vide et erreur signalée. Une panne totale n'est jamais présentée comme une absence d'achat. Une panne partielle de Yahoo reste dans `sources_en_erreur` sans être affichée.

## backend/radar.py, question large
- `rechercher(question, collecte, large=..., investisseurs=..., investisseurs_note=...)` -> date, faits, avis, pistes, relations, monde, investisseurs, signaux, corrections, limites, collecte, appels.
- Avec `complements=0`, la valeur utilisée par la réunion, cinq appels au plus : un tri, deux recherches web en parallèle, une synthèse, un contrôle. La synthèse reste le dernier élément de `appels`.
- Un lien donné par une IA est refusé s'il ne vient ni de la collecte ni de sa recherche.
- `preuve` vaut `officiel`, `deux_sources` ou `non_confirme`. `deux_sources` exige deux sites différents. La réponse ne peut pas avoir une meilleure marque que le fait le plus faible dont elle partage une source.
- Contrôle : un élément contredit est retiré, sauf la réponse principale. Une correction est toujours affichée. Si l'IA cite le passage exact, il est remplacé partout où il apparaît, avec 20 remplacements au plus. La marque d'un fait corrigé ne monte que si son propre texte a été réécrit.
- Aucun ordre d'achat. Les fonds sont filtrés par leur nom, puis par leur type quand Yahoo répond. Zéro piste est un résultat valable.

## backend/outils/reperes.py
- `completer(pistes)` ajoute prix, devise, multiple, variation sur un an, prochains résultats et, à partir de trois analystes, `objectif_analystes`, `nb_analystes` et `ecart_objectif_pct`. Il retire une piste dont le symbole est celui d'une autre entreprise ou d'un fonds.

## backend/serveur.py
- `POST /supprimer` efface le dossier d'une seule discussion. Refusé pendant sa réunion ou une réponse en cours. Un fichier resté bloqué est effacé au prochain démarrage.
