# Contrat des modules

But : repérer tôt des paris sur des entreprises (petites capitalisations, biotech, tech) et sur les cryptos, puis noter si les conseils étaient bons. Utilisateur particulier débutant, petits montants, courtier européen à 1 € par ordre. Conseils seulement : aucun ordre, aucun identifiant de courtier.

Règles communes
- Python 3.13, `uv run X.py ...`, dépendances : pandas, yfinance, bibliothèque standard. Rien d'autre.
- Chaque commande écrit UN objet JSON UTF-8 sur stdout (`sys.stdout.reconfigure(encoding="utf-8")`), avertissements sur stderr. Aucun NaN/Infinity : `null`.
- Échec : `{"ok": false, "erreur": "..."}` et code 1. Jamais de valeur inventée ni de repli silencieux.
- Une source en panne n'arrête pas les autres : elle est listée dans `sources_en_erreur`.
- Pourcentages en points (12.5 = 12,5 %). Dates ISO 8601. Timeouts réseau de 20 s maximum.
- Fonctions de calcul pures, séparées du réseau, testées hors ligne avec pytest.
- Code minimal : pas de classe, d'option ou d'abstraction non demandée.
- Aucune donnée personnelle envoyée (User-Agent générique).

## marche.py
- `snapshot TICKER` -> ok, ticker, nom, type, secteur, devise, prix, date_prix, age_jours, perime (plus de 4 jours calendaires), prix_eur, capitalisation, rendement_1m_pct, rendement_3m_pct, rendement_12m_pct, volatilite_annuelle_pct, drawdown_max_1a_pct (négatif), atr14_pct, volume_ratio (dernier volume / moyenne des 20 séances précédentes), volume_moyen_eur (montant échangé moyen par jour sur 20 séances), ecart_plus_haut_52s_pct, prochains_resultats, alertes (liste de phrases en français).
  Crypto = 365 jours par an, actions = 252. Conversion via le taux Yahoo du jour ; GBp = pence.
- `scan [--limite 10]` -> ok, date, candidats[], sources_en_erreur[]. Candidat : ticker, nom, secteur, devise, prix, capitalisation, volume_ratio, rendement_1m_pct, score, raisons[], alertes[].
  Univers : screeners Yahoo + requêtes EquityQuery (santé et tech, US et Europe). Filtres : capitalisation 100 M à 20 Md, prix >= 1, assez liquide. Le score favorise un volume anormal SANS hausse déjà faite (malus si plus de 25 % sur 1 mois). Formule simple, documentée, visible dans `raisons`.
- `mise MONTANT TICKER [--frais 1]` -> mise_eur, frais_aller_retour_eur, frais_pct, stop_prix, stop_pct, perte_au_stop_eur, perte_max_eur, alertes[].
  Stop à 2,5 ATR sous le prix. Perte au stop, frais compris, plafonnée à 20 % du montant : réduire la mise sinon. perte_max_eur = mise + frais. Alertes : frais au-dessus de 2 %, un stop ne protège pas d'un saut de prix. Refuser montant <= 0 et prix périmé.
- `backtest` -> règle : volume_ratio > 2, clôture au-dessus de la moyenne 50 jours, hausse 1 mois < 25 %. Signal à la clôture, achat à l'ouverture SUIVANTE, vente 21 séances après, frais compris. 10 ans, liste fixe d'environ 30 actions US et Europe (inclure des perdantes). Sortie : nb_trades, rendement_moyen_pct, rendement_median_pct, taux_gagnants_pct, pire_trade_pct, moyenne de l'ETF Monde (IWDA.AS) sur les MÊMES périodes, ecart_moyen_pct, limites[] (biais du survivant ; teste seulement cette règle, pas les agents).

## veille.py
- `news [TICKER]` -> ok, date, articles[], sources_en_erreur[]. Article : titre, source, url, date, theme. Moins de 3 jours, dédoublonnés, les plus récents d'abord, 60 maximum.
  Sans ticker : flux RSS par thème (géopolitique, biotech/FDA, puces/IA, énergie, défense, crypto, marchés). Avec ticker : Google News RSS + yfinance news.
- `essais [--jours 120]` -> ok, essais[] : nct_id, titre, sponsor, phase, fin_prevue, url, ticker (ou null). ClinicalTrials.gov v2, phase 3, sponsor industriel, fin principale prévue entre aujourd'hui et N jours. Ticker cherché via yf.Search, null si le nom ne correspond pas clairement.

## carnet.py (data/carnet.jsonl, une ligne par conseil, ajout seul)
- `log TICKER VERDICT --confiance 0-100 --raison TEXTE [--montant X] [--sortie TEXTE]` ; VERDICT = acheter|attendre|eviter. Le prix vient de `marche.snapshot`, jamais d'un argument. Un `acheter` sur prix périmé est refusé. Enregistre aussi le prix d'IWDA.AS.
- `score` -> pour chaque conseil, à 7, 30 et 90 jours : rendement_pct en EUR, monde_pct, ecart_pct, bon (true/false/null si pas encore échu). Entrée = première ouverture APRÈS le conseil, historique ajusté relu au moment de noter. bon : acheter si écart > 0 ; eviter si écart < 0 ; attendre si écart <= 5. Résumé par verdict et par horizon avec le nombre de cas, et l'avertissement « moins de 20 conseils : aucune conclusion ».

## moniteur.py
- `[--boucle MINUTES]` : écrit data/moniteur.html (statique, français, lisible sur téléphone, clair et sombre, aucun script ni ressource externe) : date de mise à jour, candidats du scan, essais à venir, news par thème, résumé du carnet, sources en erreur. Recharge automatique par meta refresh. Tout texte externe est échappé et seuls les liens http(s) sont acceptés.
- Une erreur garde la dernière page valide et l'affiche sur stderr. Mention visible : « À étudier, ce n'est pas un ordre d'achat ».

# Version 2 : ces points priment sur ce qui précède

## marche.py : scan
- Parcourir TOUT l'univers des requêtes sectorielles par pages (`yf.screen(..., size=250, offset=...)`), pas les 25 premiers par ordre alphabétique. Dédoublonner les cotations multiples d'une même entreprise en gardant la plus liquide.
- Présélection avec les champs déjà présents dans les réponses (volume du jour / volume moyen 3 mois, variation), puis historique téléchargé pour les 400 meilleures au plus.
- Ajouter `couverture` : total_annonce, recus, apres_filtres, historiques_demandes, historiques_recus, ecartes {raison: nombre}. Un historique manquant ou une page en échec apparaît aussi dans `sources_en_erreur`.
- Un candidat doit avoir volume_ratio >= 1.5 et un score > 0. Une liste vide est un résultat valable.
- `snapshot` : n'écarter la dernière séance pour le volume que si sa date est celle du jour ET que la séance est ouverte. Avant l'ouverture, la dernière barre est complète.

## veille.py
- `news` sans ticker lit le catalogue World Monitor cloné dans `data/worldmonitor/shared/news-catalog.server.generated.ts` (JSON après `= `, à lire avec `json.JSONDecoder().raw_decode`, sans exécuter le fichier). Ne pas copier le catalogue dans le dépôt : il est sous AGPL. Catalogue absent : l'indiquer dans `sources_en_erreur` et utiliser la courte liste intégrée.
- Thèmes -> catégories : geopolitique = full/politics, crisis, middleeast ; ia_tech = tech/ai, tech/hardware, full/ai ; science_sante = full/science + recherches Google News biotech/FDA ; energie = energy/energy ; matieres = commodity/critical-minerals, supply-chain ; crypto = finance/crypto ; marches = finance/markets, centralbanks, ipo ; defense = Breaking Defense + recherche Google News.
- Téléchargement en parallèle (16 fils maximum, 2 au plus par domaine), durée totale bornée à 90 s, 2 Mo maximum par flux. Au plus 15 articles par thème, 100 au total. Sortie `couverture` : flux_demandes, flux_ok.
- `contrats [--jours 14]` : nouveaux contrats de l'État américain (POST https://api.usaspending.gov/api/v2/search/spending_by_award/, sans clé, types A à D), filtrés sur la date de NOUVEAU contrat et non sur l'activité d'anciens contrats. Champs : entreprise, montant_usd, agence, date, description, url, ticker (ou null).
- `recherche [REQUETE]` : arXiv et Hacker News (https://hn.algolia.com/api/v1/), récents. Champs : titre, source, url, date, score.
- `sante TICKER` : via yfinance, tresorerie, flux_libre_annuel, mois_de_tresorerie (null si le flux est positif ou inconnu), dette, actions_en_circulation, vente_a_decouvert_pct, transactions_dirigeants récentes (achats sur le marché distingués des attributions gratuites), derniers documents SEC (type, date, titre, url).

## moniteur.py
- Ajouter contrats et recherche, ainsi que la couverture du scan et des news.

## prevision.py (environnement séparé, dépendances déclarées dans l'en-tête PEP 723, `uv run --script prevision.py ...`)
- Modèles : Kronos-small (code cloné à un commit figé dans `data/kronos`, poids NeoQuasar) et Chronos-3 (`amazon/chronos-3-base`, paquet chronos-forecasting). Poids au format safetensors seulement. GPU, sinon CPU.
- `prevoir TICKER [--horizon 5|21]` -> par modèle : probabilite_hausse_pct, rendement_median_pct, intervalle 10-90, plus `fiabilite` (copiée du dernier `evaluer` ; sans évaluation : "non évalué") et `peut_voter`.
- `evaluer` -> test glissant sur environ 40 titres US et Europe + BTC, dates d'origine non chevauchantes pour chaque horizon, à partir de septembre 2025 (après la publication des poids de Kronos ; pour Chronos-3, signaler que l'indépendance des données d'entraînement n'est pas garantie). Le modèle ne voit que les barres antérieures à l'origine. Comparer à deux repères : « toujours monter » et « même sens que le mois passé ».
  Sortie par modèle et horizon : nb_previsions, nb_dates, precision_sens_pct, precision_toujours_monter_pct, precision_momentum_pct, brier, brier_reference (taux de hausse connu AVANT chaque origine), intervalle de confiance à 95 % de l'écart au meilleur repère par bootstrap sur les DATES (les titres d'une même date sont corrélés). Résultat dans `data/evaluation_modeles.json`.
- `peut_voter` = vrai seulement si la borne basse de cet intervalle est > 0 ET brier < brier_reference. Ne jamais ajuster la période, les titres ou les réglages après avoir vu le résultat.
