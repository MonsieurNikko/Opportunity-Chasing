## Agent skills

### Issue tracker

Issues are tracked in GitHub Issues (MonsieurNikko/Opportunity-Chasing). See `docs/agents/issue-tracker.md`.

### Triage labels

The five default labels, unchanged. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the root. See `docs/agents/domain.md`.

## Méthode de travail

- Claude consulte l'outil `advisor`, s'il est disponible, avant chaque grande étape et avant de la déclarer finie.
- Claude délègue le code et les relectures avec `agent-run`. Antigravity utilise un modèle Gemini choisi selon la difficulté : Hydrogen (simple), Neon (courant), Carbon (difficile ou relecture).
- Copilot sert seulement à relire le code. Il n'en écrit pas, sauf demande explicite. Les relectures passent d'abord par Antigravity ou Claude, jamais par l'auteur du code. Si les autres quotas sont épuisés, Claude code lui-même.
- Le code part d'abord chez Codex Luna (`agent-run -p codex -l 1`) ou Antigravity Hydrogen (`agent-run --antigravity -l 1`). S'ils n'y arrivent pas, chez Claude Haiku, après avis de l'advisor. Claude corrige lui-même seulement si tous échouent. Il garde le plan et les vérifications.
- Quand Claude a besoin de discuter d'un choix, il en parle avec Codex Sol (`agent-run -p codex -l 2 --ro`). Deux sessions Codex à la fois au maximum. Jamais `-l 3` (Astra) sans demande explicite.
- Tout travail a son ticket GitHub, créé avant de commencer : nouvelle demande, correction, défaut trouvé en route ou limite connue à traiter. Chaque commit cite son numéro.
- Une étape correspond à un ticket. Claude l'annonce en une phrase, attend l'accord, puis montre le résultat.
- Un ticket est fini quand tous ses critères sont vérifiés, que les tests passent et qu'une autre IA a relu. Claude le fusionne alors dans `main`, pousse, ferme le ticket avec les preuves, puis supprime la branche et la copie de travail.
- Après chaque fusion, un petit modèle peu coûteux (`agent-run -k explore -l 1 --ro`) liste les fichiers inutiles. Il ne supprime rien. Claude vérifie que chaque fichier ne sert plus et ne contient rien d'unique, puis le supprime. Jamais `data/`, ni un fichier que personne n'a su expliquer : dans ce cas, demander.

## Automatisation en Python

- Dans tout le projet, avant de confier une tâche à une IA ou de la refaire à la main, vérifier si Python peut l'exécuter de façon fiable.
- Automatiser autant que possible les tâches utiles et répétitives, notamment la collecte de données, la lecture de fichiers, l'extraction, le nettoyage, les calculs, les vérifications et la génération de rapports.
- Réutiliser ou compléter les scripts existants. Créer un script Python réutilisable quand il répond à un besoin réel et permet de gagner du temps ou d'économiser des tokens. Éviter les scripts en double et les fichiers sans usage.
- Réserver les modèles aux tâches qui demandent de comprendre, de raisonner ou de prendre une décision. Les scripts leur fournissent les résultats utiles avec leurs sources et signalent les erreurs.
- Chaque nouvelle automatisation doit pouvoir être relancée facilement et être vérifiée par un test adapté à son usage.
- Concevoir les scripts pour un démarrage rapide et une consommation de mémoire maîtrisée. Charger les données et les dépendances au moment où elles sont utiles, traiter les gros fichiers par morceaux quand c'est possible et réutiliser les résultats encore valides. Limiter les tâches parallèles aux ressources disponibles.
- Pour les traitements coûteux ou fréquents, mesurer sur des données représentatives le temps de démarrage, le temps total et le pic de mémoire. Comparer les résultats avant et après une optimisation. Préserver leur exactitude, leur couverture et leur fraîcheur, ainsi que les contrôles de sécurité.

## Design : ce qui fait « site généré par IA »

À vérifier à l'œil et dans le code avant de finir un ticket qui touche la page :

- Décor : flèches, étincelles, trame de petits points, fond crème, halo flou, dégradé décoratif, effet pixel, bordure colorée à gauche.
- Mise en page : tout en cartes, trois blocs côte à côte, sections numérotées, petit titre au-dessus du grand, pastilles, rond vert d'état, apparition au défilement.
- Texte : un mot en italique dans un titre, police Instrument Serif, phrases de deux mots, les mots « simple » et « vrai » comme arguments, chiffres inventés.

Exceptions voulues : la bulle de pensée d'une équipe et les pancartes de vote dans la salle 3D. La démo contient des chiffres inventés et le dit à l'écran.
