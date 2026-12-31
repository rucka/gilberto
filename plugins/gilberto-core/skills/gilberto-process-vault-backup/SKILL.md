---
name: gilberto-process-vault-backup
description: Back up the vault to a local or sync folder, Dropbox, Google Drive or Internxt, schedule it with an OS job, check status, and restore a snapshot on the same or another machine. Use to configure a destination, run or schedule backups, list snapshots, or recover the vault.
---

# gilberto-process-vault-backup

LIFECYCLE step. `script.py` does every filesystem and network action; you ask, confirm and report. Never copy, write or delete vault files yourself. Never ask for, echo or store a token: provider credentials live in the keychain, outside the vault, and chat never carries them.

If the owner pastes a token, do not repeat or use it; ask them to revoke it. For Google Drive, direct them to register a dedicated `drive.file` backup profile in the OS keychain outside chat, then configure the destination with `configure --kind google --target <profile>` once the profile exists.

Locate the installed directory containing this SKILL.md and script.py using the assistant-provided skill location or plugin manifest. Set GILBERTO_BACKUP_SKILL_DIR to that absolute directory; stop if it cannot be located. On macOS, Linux and WSL:

```bash
python3 "$GILBERTO_BACKUP_SKILL_DIR/script.py" <command> [options]
```

On Windows PowerShell, set `$env:GILBERTO_BACKUP_SKILL_DIR` to the same installed directory and run `python "$env:GILBERTO_BACKUP_SKILL_DIR/script.py" <command> [options]` (or `py -3` when appropriate). Pass paths with spaces as quoted arguments. Output is JSON; exit 1 reports an error.

Internxt writes packed version 2 snapshots for manual and scheduled runs. Small files share packs and large files are divided into 8 MiB blocks. Local capture finishes before upload. Storage counters refer to packs and blocks. Verify and restore check the original file hashes. Current Gilberto also reads version 1 snapshots. Upgrade the restore machine before creating version 2 backups. Use `run --legacy-objects` for a manual backup for older restore clients or `run --packed` to opt in at another destination.

Format: `gilberto-backup/<vault-id>/objects/<sha256>` + `snapshots/<UTC>.json`. Only new or damaged objects are uploaded. The snapshot manifest lists each file’s path, size and SHA-256 and is published after the objects pass readback. Nothing is ever deleted at the destination. No encryption is added: the provider's applies (Internxt is end-to-end), so say so when the owner asks.

## What is backed up

All user vault data, including `_ingest/`. Excluded and always reported: caches, repository internals (`.git`), pre-restore copies, symlinks, backup lock/state, and sensitive in-vault files (`_secrets/`, `.env`, `*.pem`, `*.key`). Secrets stored outside the vault (keychain) are never included: move them with `utility-secrets-export`. Ordinary runs list `excluded` and `sensitive_excluded`. With `--baseline`, report only counts by reason. Include sensitive files only when the owner explicitly asks: `run --include-sensitive`.

## Commands

| Goal | Command |
| --- | --- |
| Add destination | `configure --kind local\|dropbox\|google\|internxt --target <folder\|profile> [--name <slug>] [--folder <new-slug>]` |
| Back up now | `run [--destination <name>] [--include-sensitive] [--baseline <file>]` |
| Status | `status` (cadence, last result per destination, snapshot count and latest) |
| Snapshots | `list [--destination <name>]` |
| Verify exact snapshot (read-only) | `verify --snapshot <UTC> [--destination <name>] [--full] [--baseline <file>]` |
| Repair missing Internxt objects | `repair --destination <name> --snapshot <UTC> --from-local <backup store> --max-objects <1–100> --confirm --single-writer [--resume-plan] [--refresh-plan] [--seed-hints <file>]` |
| Restore | `restore [--destination <name>] [--snapshot <UTC>] [--into <dir>] [--baseline <file>] [--plan-token <token>] [--confirm]` (`--confirm` needs the previewed `--snapshot` and `--plan-token`) |
| Schedule | `schedule --time HH:MM [--opt-in <cloud destination>]` · `unschedule` |

- **configure**: `local` target is an absolute folder (a Dropbox/Drive/OneDrive sync folder or mounted path); provider targets are a profile name (`default` for Internxt). It runs a write probe and saves to `anatomy/integrations/backup.md` (references only). Exit 1 `auth`: the owner registers the `<profile>-backup` profile (see the connector's `utility-<provider>-backup` skill) or runs `internxt login` + `internxt webdav enable`; then retry. A missing connector → give the plugin install command (`/plugin install connector-<provider>@gilberto`).
- **run**: report uploaded, reused, repaired and excluded counts, and `verification_scope`: `local` means only the folder or sync cache was verified (not provider replication); `remote` means the configured provider adapter verified objects and manifest readback. Legacy unscoped success is `unverified`. A cloud destination whose selected adapter uses local storage or lacks explicit remote scope is refused with `BACKUP_SCOPE_UNVERIFIED`; do not change the owner's connector configuration silently. A failure before manifest publication leaves the previous snapshot latest. A manifest may be visible after an uncertain write/readback; visibility is not verification. The next run retries; report the typed error (`auth`, `rate-limit`, `not-found`, `provider`, `HASH_MISMATCH`).
- **schedule**: an OS job (launchd, systemd timer or cron, Task Scheduler) runs `script.py run --unattended` daily, with no assistant. Cloud destinations are refused with `AUTO_WRITE_REQUIRED` until the owner opts in: explain that the scheduled job will upload vault data unattended, and only after an explicit yes rerun with `--opt-in <name>` (recorded as `auto_write: [backup]`, ADR-0003). A scheduled run skips non-opted cloud destinations and adds a pending task. `unschedule` removes the job and revokes unattended cloud opt-in; scheduling again requires explicit consent.

  For `AUTO_WRITE_REQUIRED`, name every destination from the error and state the exact proposed command, preserving the requested time and adding `--opt-in <destination>` for each. Ask whether the owner consents to unattended uploads; run the command only after consent. For example, Dropbox destination `dropbox-work` at 02:30 requires `schedule --time 02:30 --opt-in dropbox-work`.

## Fresh Internxt recovery check

Get owner authorization for the upload and full download. Confirm the installed CLI, backup skill and Internxt connector versions and support for `--baseline`. Use the authenticated, certificate-pinned local WebDAV service. Stop competing writers, allow space for staging and restore, and use an unused folder and destination name. Keep the old destinations and history.

1. Run `configure --name <name> --kind internxt --target default --folder <new-slug>`. Require remote scope. Configuration changes the vault, so finish it before measuring the source.
2. Run `run --destination <name> --baseline <file>` with a new absolute file in a private local directory outside the vault and sync folders. Keep it private. It records eligible paths, sizes, SHA-256 values and the sensitive-file choice. Record the returned snapshot, file count, logical bytes and exclusions by reason. Empty files count. Distinct paths with identical bytes count as separate files. A scan or read failure stops publication. After an Internxt upload, the backup briefly retries a missing readback without sending a second upload. A persistent absence or digest mismatch stops publication. On source drift, stabilize the vault and start again with a new baseline.
3. Run `verify --destination <name> --snapshot <id> --baseline <file> --full`. Require remote scope, exact baseline agreement and verified integrity. Each shared object needs one full download. On timeout or rate limiting, leave verification outstanding and retry this exact snapshot after recovery.
4. Preview `restore --destination <name> --snapshot <id> --baseline <file> --into <empty-dir>` in an existing empty directory outside the source vault. Keep the source root selected throughout. Use real paths without symlinks. Stop if declined. Only after explicit confirmation, repeat with `--plan-token <preview-token> --confirm`. The script rechecks staged bytes before applying files, then compares the source and restored files with the baseline. Require zero missing, extra or mismatched eligible paths and matching counts and bytes.

If `BACKUP_SOURCE_CHANGED` or `RESTORE_MISMATCH` occurs after placement, preserve the target for inspection. Use a new empty directory for the next attempt. An earlier preview token may be stale after an upgrade. Preview again before requesting confirmation.

Report versions, scope, aggregate comparisons, exclusion counts, remaining uncertainty and incomplete steps. Keep paths, hashes, contents, tokens and credentials out of shared evidence. Storage usage and object counts alone cannot establish recovery.

## Verify and repair incomplete snapshots

Use `verify --snapshot <UTC> --destination <name>` to read the pinned manifest and list its referenced object addresses at that destination. It reports unique/missing counts and scope. Zero missing means **inventory coverage only**, not byte integrity; use `--full` to download and check every object's SHA-256 and size. A missing object yields `BACKUP_INCOMPLETE`; provider errors (including rate limits) never mean successful verification. Treat local coverage as local only.

If Internxt has a remote manifest but missing addresses, preserve all snapshots and the local source. The standard connector supports a bounded repair from a local backup store containing the **byte-identical manifest** and matching content-addressed objects. Do not run concurrently with other backup/sync writers. Before each repair batch verify no other writer is active and explain the exact destination, snapshot, source folder, and bound; obtain the owner's confirmation. Use `repair --destination <name> --snapshot <UTC> --from-local <absolute store containing vault-id> --max-objects 10 --confirm --single-writer`. Other adapters without a single-attempt missing-object write are refused. The command never modifies manifests or deletes content: it rechecks the pinned manifest and a missing address, validates the local source hash, then writes once and reads back. Provider writes are not atomic create-if-absent; the single-writer precondition is essential. Every provider request within repair is single-attempt: it stops immediately on conflicts, rate limits, or uncertain writes. Wait for provider recovery and rerun from fresh inventory; never blindly replay an ambiguous write. The remaining count refers to the batch's initial inventory, not a fresh coverage claim. Independently run `verify` (and `--full` when feasible) before reporting recoverability. Do not include sensitive entries without explicit owner opt-in. A normal direct provider backup run can also repair current vault content incrementally when limits allow.

### Resume a large repair without repeating inventory

For large stores, add `--resume-plan` to the confirmed repair command. The first batch creates a private atomic checkpoint under the user's local `~/.gilberto/repair-plans/` (outside the vault and source store), bound to destination name/provider/profile/folder, vault ID, snapshot, source path and exact manifest SHA-256. Subsequent batches reuse the remaining candidate digests; a fresh remote GET and existence check, source digest and size, pinned manifest check and single-attempt write/readback remain mandatory. A stale valid hint is skipped, a corrupt or conflicting item stops the batch. The checkpoint advances only after verified remote bytes; an ambiguous write or checkpoint failure leaves the hint for a fresh check next time. Never retry provider errors in the same batch.

If the first WebDAV inventory repeatedly times out, an independently obtained provider inventory can supply missing-object hints. Calculate the missing digests against the exact selected snapshot, write **only one lowercase SHA-256 hex digest per line** to an absolute regular local file outside the vault and source store, and add `--seed-hints <file>` to the confirmed `--resume-plan` command. Do not include a manifest, path, credentials or destination metadata. The file is size-bounded by the manifest and all hints must be distinct manifest members; it can only initialize a plan or explicitly refresh a valid matching one. The mechanic rebinds the exact remote/local manifest and identity before use and performs the same fresh absence and hash checks; it never treats hints as evidence of remote absence or completeness. A seeded result reports `hints_seeded: true` and `inventory_scanned: false`. Omitted or stale hints must be caught by final independent verification.

A resumed result reports `inventory_scanned` and `remaining_hints`, not a remote missing-object count. When hints reach zero, coverage is still `verification-required`: perform independent `verify --snapshot <UTC> --destination <name> --full` before reporting recoverability. If the new inventory still shows missing addresses, add `--refresh-plan` together with `--resume-plan` to explicitly rebuild valid matching hints from a fresh inventory. Do not refresh on an error, alter an invalid/mismatched plan, or edit it manually. A corrupt, unsafe or mismatched checkpoint fails closed. Keep the existing no-competing-writer, batch-size, sensitive-data and confirmation requirements. This does not change provider quotas or authorize an automatic retry.

## Restore

1. Preview (default, writes nothing): `restore` → `{new, overwrite, unchanged, local_only, excluded}`. Show counts and the overwrite and local-only paths; state what was excluded from the backup.
2. Ask: "Restore snapshot `<name>` into `<target>`?" Only on an explicit yes run the same command with the previewed `--snapshot <name> --plan-token <token> --confirm` using both values from the preview; if `RESTORE_PLAN_CHANGED` is reported, obtain and show a fresh preview.
3. Apply stages every object and verifies its hash first; any mismatch aborts with nothing written. Overwritten files are copied to `_pre-restore/<UTC>/`; local-only files stay; nothing is deleted. Report `restored`, `overwritten`, `pre_restore`, `local_only`.

If preview or apply reports `RESTORE_RECOVERY_REQUIRED`, explain that recovering may change the vault; ask for explicit confirmation before `recover --into <vault path> --confirm`. Then obtain and show a fresh restore preview. If recovery reports `RESTORE_RECOVERY_CONFLICT`, preserve the named file by moving it outside the vault, leave the journal and recovery key untouched, and retry recovery on the same machine and account. Never silently remove a conflicting file.

Refused: a target that is neither a vault nor empty (`RESTORE_TARGET_REFUSED`), unsafe or symlinked paths (`UNSAFE_PATH`), corrupt snapshots (`INVALID_SNAPSHOT`). Several vaults at one destination → `VAULT_ID_REQUIRED`: ask which, pass `--vault-id`.

### On a new machine (no vault)

Reached from `/gilberto` setup. Bootstrap first (`gilberto install`, via the `gilberto` skill), then restore over it with one confirmation:

```bash
python3 "$GILBERTO_BACKUP_SKILL_DIR/script.py" restore --kind <kind> --target <folder|profile> --into <vault path> [--vault-id <id>]
```

Show the preview, ask once, rerun with `--snapshot <name> --plan-token <token> --confirm` using the preview values. Then offer, never run unasked: `utility-secrets-import` for credentials (they are not in the backup), re-installing skills with the assistant plugin command, and `configure` + `schedule` for this machine.

## Concurrency

One backup or restore per vault at a time (OS lock, released if the process dies): `BACKUP_LOCKED` → another run is active; wait and retry.

A non-empty staging directory may remain after a crash. On `RESTORE_RECOVERY_CONFLICT`, preserve the entire directory named in the error by moving it outside the vault, without deleting or editing its contents. Keep the journal and recovery key, then retry confirmed recovery on the same machine and account. Recovery is not automatic. Recovery never deletes: restored files and leftover staging are quarantined under `_pre-restore/<timestamp>/{restored,staging}/` in the vault; tell the user to review and remove them.
