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

## Wikilink rewrite + verification

After the plan step, wikilinks in planned `.md` files are rewritten to the new `intelligence/<topic>/...` paths (alias, `#heading`, `![[embed]]` preserved; code fences/inline code, `[text](path.md)` and URLs untouched). Resolution uses the plan (source → target); an ambiguous basename (≥2 candidates) resolves by path relative to the linking file, else is left untouched. Non-md assets resolve by full filename. Idempotent: after `--apply`, a re-run reports no `update` or `link` rows and writes nothing.

```bash
pnpm --filter @gilberto/migrations import-intelligence <config.json>            # dry-run: planned link changes, nothing written
pnpm --filter @gilberto/migrations import-intelligence <config.json> --apply    # writes the same rewrites
pnpm --filter @gilberto/migrations import-intelligence <config.json> --strict   # exit 1 if unresolved links
```

Report lines: `link <file>:<line> <before> -> <after>`; `unresolved <file>:<line> <raw> (<reason>)` with reason `missing-target | ambiguous | denied-target`; `error <file>: <message>` for unreadable files (others continue). Unresolved links never block (exit 0) unless `--strict`. Links to deny-listed files are never rewritten.
