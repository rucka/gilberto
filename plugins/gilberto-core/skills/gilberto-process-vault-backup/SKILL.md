---
name: gilberto-process-vault-backup
description: Back up the vault to a local or sync folder, Dropbox, Google Drive or Internxt, schedule it with an OS job, check status, and restore a snapshot on the same or another machine. Use to configure a destination, run or schedule backups, list snapshots, or recover the vault.
---

# gilberto-process-vault-backup

LIFECYCLE step. `script.py` does every filesystem and network action; you ask, confirm and report. Never copy, write or delete vault files yourself. Never ask for, echo or store a token: provider credentials live in the keychain, outside the vault, and chat never carries them.

```bash
python3 "$(dirname "$0")/script.py" <command> [options]   # stdout JSON; exit 1 = {errors:[{code}]}
```

Format: `gilberto-backup/<vault-id>/objects/<sha256>` + `snapshots/<UTC>.json`. Only new content uploads; the snapshot manifest (path, size, sha256) is written **last**, so an interrupted or failed run leaves the previous snapshot latest. Nothing is ever deleted at the destination. No encryption is added: the provider's applies (Internxt is end-to-end), so say so when the owner asks.

## What is backed up

All user vault data, including `_ingest/`. Excluded and always reported: caches, repository internals (`.git`), pre-restore copies, symlinks, backup lock/state, and sensitive in-vault files (`_secrets/`, `.env`, `*.pem`, `*.key`). Secrets stored outside the vault (keychain) are never included: move them with `utility-secrets-export`. Every run result lists `excluded` and `sensitive_excluded`: disclose them. Include sensitive files only when the owner explicitly asks: `run --include-sensitive`.

## Commands

| Goal | Command |
| --- | --- |
| Add destination | `configure --kind local\|dropbox\|google\|internxt --target <folder\|profile> [--name <slug>]` |
| Back up now | `run [--destination <name>] [--include-sensitive]` |
| Status | `status` (cadence, last result per destination, snapshot count and latest) |
| Snapshots | `list [--destination <name>]` |
| Restore | `restore [--destination <name>] [--snapshot <UTC>] [--into <dir>] [--plan-token <token>] [--confirm]` (`--confirm` needs the previewed `--snapshot` and `--plan-token`) |
| Schedule | `schedule --time HH:MM [--opt-in <cloud destination>]` · `unschedule` |

- **configure**: `local` target is an absolute folder (a Dropbox/Drive/OneDrive sync folder or mounted path); provider targets are a profile name (`default` for Internxt). It runs a write probe and saves to `anatomy/integrations/backup.md` (references only). Exit 1 `auth`: the owner registers the `<profile>-backup` profile (see the connector's `utility-<provider>-backup` skill) or runs `internxt login` + `internxt webdav enable`; then retry. A missing connector → give the plugin install command (`/plugin install connector-<provider>@gilberto`).
- **run**: report uploaded, reused, repaired and excluded counts. A failed destination keeps its previous snapshot latest and is retried by the next run; report the typed error (`auth`, `rate-limit`, `not-found`, `provider`, `HASH_MISMATCH`).
- **schedule**: an OS job (launchd, systemd timer or cron, Task Scheduler) runs `script.py run --unattended` daily, with no assistant. Cloud destinations are refused with `AUTO_WRITE_REQUIRED` until the owner opts in: explain that the scheduled job will upload vault data unattended, and only after an explicit yes rerun with `--opt-in <name>` (recorded as `auto_write: [backup]`, ADR-0003). A scheduled run skips non-opted cloud destinations and adds a pending task. `unschedule` removes the job and revokes unattended cloud opt-in; scheduling again requires explicit consent.

## Restore

1. Preview (default, writes nothing): `restore` → `{new, overwrite, unchanged, local_only, excluded}`. Show counts and the overwrite and local-only paths; state what was excluded from the backup.
2. Ask: "Restore snapshot `<name>` into `<target>`?" Only on an explicit yes run the same command with the previewed `--snapshot <name> --plan-token <token> --confirm` using both values from the preview; if `RESTORE_PLAN_CHANGED` is reported, obtain and show a fresh preview.
3. Apply stages every object and verifies its hash first; any mismatch aborts with nothing written. Overwritten files are copied to `_pre-restore/<UTC>/`; local-only files stay; nothing is deleted. Report `restored`, `overwritten`, `pre_restore`, `local_only`.

Refused: a target that is neither a vault nor empty (`RESTORE_TARGET_REFUSED`), unsafe or symlinked paths (`UNSAFE_PATH`), corrupt snapshots (`INVALID_SNAPSHOT`). Several vaults at one destination → `VAULT_ID_REQUIRED`: ask which, pass `--vault-id`.

### On a new machine (no vault)

Reached from `/gilberto` setup. Bootstrap first (`gilberto install`, via the `gilberto` skill), then restore over it with one confirmation:

```bash
python3 script.py restore --kind <kind> --target <folder|profile> --into <vault path> [--vault-id <id>]
```

Show the preview, ask once, rerun with `--snapshot <name> --plan-token <token> --confirm` using the preview values. Then offer, never run unasked: `utility-secrets-import` for credentials (they are not in the backup), re-installing skills with the assistant plugin command, and `configure` + `schedule` for this machine.

## Concurrency

One backup or restore per vault at a time (OS lock, released if the process dies): `BACKUP_LOCKED` → another run is active; wait and retry.
