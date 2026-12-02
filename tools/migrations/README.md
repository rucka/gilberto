# @gilberto/migrations

Config-driven import of a markdown folder into `intelligence/`. Dry-run by default.

## Usage

```bash
pnpm --filter @gilberto/migrations import-intelligence <config.json>            # dry-run: report only
pnpm --filter @gilberto/migrations import-intelligence <config.json> --apply    # write planned files
```

## Config (JSON)

```json
{
  "source": "/path/to/markdown-folder",
  "vault": "/path/to/vault",
  "include": ["**/*.md"],
  "exclude": ["**/drafts/**"],
  "topics": { "notes": "example-topic", "notes/deep": "other-topic" },
  "deny": ["*.secret"]
}
```

- `topics`: source folder → `intelligence/<topic>/`; longest folder prefix wins; unmapped folders are skipped.
- `include` defaults to `**/*`; `exclude` defaults to none.
- `deny` extends the hardcoded deny-list (`credentials*.json`, `*.pem`, `*.key`, `.env*`); it cannot remove entries.

## Report

One line per file: `action source -> target (reason)`; actions `create | update | skip | denied`. `update` carries a textual diff. Frontmatter is normalized (`title`, `type`, `created`, `updated`, `tags`); other keys kept as `$legacy_<key>`.

Errors (exit 1, nothing written): missing/unreadable source, invalid config (names the field), two sources mapping to one target. Symlinks escaping the source root are skipped and reported.
