# Migrate delivery to Pair 0.6

## Context

Gilberto used Pair 0.5.2, legacy autonomy presets and cost-class workflow profiles. Pair 0.6 expresses policy in workflow steps and uses configurations that name concrete models.

## Decision

- Pin the installed knowledge base to `0.6.0-pre.3`. Use the release artifacts and retain the repository's agent entry documents.
- Use `full` for Draft stories and `delivery` for Ready stories. Set the default workflow to `delivery`.
- Use the `astra-6-3` Codex configuration and allow two concurrent cards. Claude retains the shipped configurations when explicitly selected.
- Require explicit approval for red and unclassified work. Keep CI, reviewed-head and local PR gates in the delivery workflow.
- Run the existing pnpm install command in card worktrees before their local gates.

## Run

```bash
pair-cli run full --engine codex --filter 'user story' --status Draft --dry-run
pair-cli run full --engine codex --filter 'user story' --status Draft --autonomous
```

The previous adoption document records the legacy policy. The workflow YAML and configuration now govern the run.
