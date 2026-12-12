# Migrate delivery to Pair 0.6

## Context

Gilberto used Pair 0.5.2, legacy autonomy presets and cost-class workflow profiles. Pair 0.6 expresses policy in workflow steps and uses configurations that name concrete models.

## Decision

- Pin the workspace CLI to the official release archive and record its integrity in the lockfile.
- Pin the installed knowledge base to `0.6.0-pre.3`. Use the release artifacts and retain the repository's agent entry documents.
- Use `full` for Draft stories and `delivery` for Ready stories. Set the default workflow to `delivery`. Keep the steps inline in `full` because this prerelease rejects namespaced loop IDs at execution time.
- Use the `astra-6-3` Codex configuration and allow two concurrent cards. Claude retains the shipped configurations when explicitly selected.
- Require explicit approval for every merge. The 0.6.0-pre.3 host requires approval tied to the exact PR head, including green and yellow work. Keep CI, reviewed-head and local PR gates.
- Run the existing pnpm install command in card worktrees before their local gates.

## Run

```bash
pair-cli run full --engine codex --filter 'user story' --status Draft --dry-run
pair-cli run full --engine codex --filter 'user story' --status Draft --autonomous
```

The watch aliases were retired with the old driver. Re-running a named workflow resumes its recorded checkpoints.

The previous adoption document records the legacy policy. The workflow YAML and configuration now govern the run.
