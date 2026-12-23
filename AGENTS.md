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
- Une étape correspond à un ticket. Claude l'annonce en une phrase, attend l'accord, puis montre le résultat.
