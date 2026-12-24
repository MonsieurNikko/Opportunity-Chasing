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
- Codex sert peu, car son quota de 5 heures part vite : Claude code plus que lui. Une session Codex à la fois, deux au maximum, avec `-l 1` (Luna) pour une tâche mécanique ou `-l 2` (Sol) pour le reste. Jamais `-l 3` (Astra) sans demande explicite.
- Tout travail a son ticket GitHub, créé avant de commencer : nouvelle demande, correction, défaut trouvé en route ou limite connue à traiter. Chaque commit cite son numéro.
- Une étape correspond à un ticket. Claude l'annonce en une phrase, attend l'accord, puis montre le résultat.
- Un ticket est fini quand tous ses critères sont vérifiés, que les tests passent et qu'une autre IA a relu. Claude le fusionne alors dans `main`, pousse, ferme le ticket avec les preuves, puis supprime la branche et la copie de travail.
- Après chaque fusion, un petit modèle peu coûteux (`agent-run -k explore -l 1 --ro`) liste les fichiers inutiles. Il ne supprime rien. Claude vérifie que chaque fichier ne sert plus et ne contient rien d'unique, puis le supprime. Jamais `data/`, ni un fichier que personne n'a su expliquer : dans ce cas, demander.

## Design : ce qui fait « site généré par IA »

À vérifier à l'œil et dans le code avant de finir un ticket qui touche la page :

- Décor : flèches, étincelles, trame de petits points, fond crème, halo flou, dégradé décoratif, effet pixel, bordure colorée à gauche.
- Mise en page : tout en cartes, trois blocs côte à côte, sections numérotées, petit titre au-dessus du grand, pastilles, rond vert d'état, apparition au défilement.
- Texte : un mot en italique dans un titre, police Instrument Serif, phrases de deux mots, les mots « simple » et « vrai » comme arguments, chiffres inventés.

Exceptions voulues : la bulle de pensée d'une équipe et les pancartes de vote dans la salle 3D. La démo contient des chiffres inventés et le dit à l'écran.
