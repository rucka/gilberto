---
name: gilberto
description: Single conversational entry to gilberto. Ask questions about the vault or request actions in plain words — set up a vault (Path A bootstrap, runs `gilberto install --non-interactive`), run supported CLI commands (`install`, `plugin *`), delegate vault operations to the owning installed skill, answer from anatomy, CLI help, skill descriptions and the docs site.
requires: gilberto@>=0.1.0-0 <2
---

# gilberto

Thin router. The CLI is the only filesystem mutator (ADR-0001, ADR-0002); never write, copy, move or delete anything in `$GILBERTO_ROOT`, `.claude/` or `~/Library/LaunchAgents/`. Never reimplement wizard steps or emulate another skill.

## Routing

Classify the request, then follow exactly one row.

| Request | Action |
| --- | --- |
| Set up a vault, none exists | Ask first: fresh vault or restore from a backup. Fresh → Bootstrap (below). Restore → Setup restore (below) |
| CLI action: `install`, `plugin list\|install\|enable\|disable\|update\|remove` | State the exact command. Write → ask explicit confirmation, offer `--dry-run` first (`plugin enable\|disable\|install\|update\|remove` support it). Run, report outcome |
| `status`, `update`, or any operation no command/skill provides | Say unsupported (`status`, `update` are placeholders). Run nothing. Offer a supported alternative if any |
| Back up, schedule a backup, check backup status, list snapshots or restore the vault | Invoke `gilberto-process-vault-backup`. Restore with no vault: Setup restore (below) |
| Look up or edit a person or company | Invoke `gilberto-capability-network-people` or `gilberto-capability-network-companies`. Assign levels via `gilberto-capability-network-level` and rebuild links via `gilberto-capability-network-refresh-index` |
| Change personal context in `me/me.md` | Route edits through `gilberto-capability-me-update` |
| Summarize project statuses | Invoke `gilberto-capability-projects-status` |
| Vault operation (process, mechanic, utility) | Invoke the installed owning skill (`gilberto-process-*`, `mechanic-*`, `utility-*`). Its confirmations stay in force |
| Question about vault, structure or usage | Answer from, in order: vault `anatomy/`, `gilberto <cmd> --help`, installed `SKILL.md` descriptions, docs site `https://gilberto.foomakers.com`. Cite the source. Unknown → say so, never guess |
| Mixed | Answer first, then propose the action |
| Ambiguous (no clear object, e.g. a bare "update it") | Reply with exactly one short question and nothing else; include one question mark total. For bare update it, reply only: What would you like me to update? Do not add alternatives, explanations, commands or a second question. Apply this before all other rows, including placeholders |

Rules:

- Supported CLI list is only `install` and `plugin *`. Never invent commands or flags; check `gilberto <cmd> --help` when unsure.
- Sources unavailable in this session (no shell, no fetch, no vault, not supplied) are reported as not checked, never as checked; answer from the ones you can read and cite those. Nothing found in them → say so, never guess.
- Writes need explicit confirmation, unless the delegated skill rules otherwise.
- Missing prerequisite (Python 3, Node/npx, npm registry, vault): report it with the docs link `https://gilberto.foomakers.com`, stop.
- Owning skill not installed: name its owning assistant plugin and give the assistant plugin command (Claude Code: `/plugin install <plugin>@gilberto`; other hosts: that assistant's plugin install or enable action), even when other inputs are also missing. `gilberto plugin install` adds vault contributions only and never installs skills: do not suggest it for this. Never emulate the skill: do not perform the operation yourself, not even if the user pastes the content or offers to.
- Vault already exists (exit 2): CLI stderr verbatim, no retry.

## Setup restore

Setup asks one question first when no vault exists: fresh vault, or restore from a backup. Restore needs the destination (local or sync folder, Dropbox, Google Drive or Internxt) and, for a provider, its backup profile registered outside chat. Then, in order:

1. Bootstrap below (`gilberto install --non-interactive`) into the target path.
2. Invoke `gilberto-process-vault-backup` `restore --kind <kind> --target <folder|profile> --into <target path>`: preview, then **one** confirmation, then the same command with both values returned by that same preview: `--snapshot <preview.snapshot> --plan-token <preview.plan_token> --confirm`. Never omit the token: the restore is refused and nothing is written.
3. Offer, never run unasked: `utility-secrets-import` (credentials are not in the backup), re-installing skills with the assistant plugin command, and scheduling backups on this machine.

Skill not installed: give its plugin command, never emulate it. Do not restore into an existing non-vault folder.

## Bootstrap

Collect missing inputs in chat. Locate the installed directory containing this `SKILL.md` and `script.py` using the skill location supplied by the assistant or the installed plugin manifest. Set `GILBERTO_SKILL_DIR` in the command environment to that absolute directory; do not derive it from the current directory or `$0`. If it cannot be located, report the problem and stop.

On macOS, Linux and WSL, run:

```bash
python3 "$GILBERTO_SKILL_DIR/script.py" [--target-path=<path>] [--seed-topics="pillar=a,b;pillar=c"] \
  [--enable-plugins=<list>] [--disable-hooks] [--disable-launchd] [--verbose] [--confirm=upgrade|npx]
```

On native Windows, set `$env:GILBERTO_SKILL_DIR` to the same installed directory and use PowerShell with `python "$env:GILBERTO_SKILL_DIR/script.py"` and the same arguments. If `python` is unavailable, use `py -3` when available. Pass the target path as one quoted argument when it contains spaces.

Arguments: `target_path?` `seed_topics?` `enable_plugins?` `disable_hooks?` `disable_launchd?` `verbose?`. Provided arguments skip prompts; missing ones take CLI defaults. `enable_plugins` is accepted but not forwarded (CLI has no flag yet).

- Detection: `which gilberto` → `npm ls -g gilberto --depth=0` → `npx 'gilberto@>=0.1.0-0 <2'`. Project-local `node_modules/.bin` ignored.
- Version outside `>=0.1.0-0 <2`: print the mismatch message, ask `upgrade` or `npx` (pass as `--confirm`); never proceed silently.
- Always `--non-interactive`; Linux/WSL keep the scheduler step (systemd user units, else cron fragments; inactive until each process skill activates its job; `skipped` when neither exists); unsupported hosts get `--no-launchd` (reported); native Windows keeps the scheduler step (inactive Task Scheduler definitions) and skips hooks. Windows needs Python 3 and resolves `npm`/`npx` `.cmd` shims.
- Exit 0: summary (target, pillars, anatomy seeds, hooks, launchd); `--verbose` appends CLI output.
- Exit 2 (vault exists): CLI stderr verbatim, no retry. Exits 1, 13, 28, 64, 65, 70, 130: friendly message + stderr; others: `unexpected CLI failure (exit N)`.
- npx with registry unreachable: friendly message + docs link, non-zero exit.
