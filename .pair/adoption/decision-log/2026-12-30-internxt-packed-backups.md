# Internxt packed backups

**Date** 2026-12-30

**Status** Accepted

**Scope** #348, Internxt backup, verification and restore

## Context

The first backup of a vault with about 19,182 eligible files and 589 MB of logical data must finish with full remote verification within 15 minutes. The original WebDAV format spent most of its time on separate requests for small files. A serialized packed trial uploaded about 55 MB in 195 seconds of PUT requests. The largest file was about 286 MB.

## Decision

Internxt writes version 2 snapshots by default. Assign small files to 32 stable buckets by hash and pack up to 8 MiB. Break large files into 8 MiB blocks. Capture and hash the vault locally before upload. Spool the selected bytes to a private temporary file and confirm source stability before issuing remote writes. Limit ordinary Internxt transfer concurrency to six requests within one vault lock. Publish the manifest after each stored object passes readback. Full verification checks pack layouts, member hashes and the original hashes of segmented files. The restore process uses the same checks before placing files.

Keep existing version 1 manifests and objects in place. The current reader supports both versions. Upgrade restore clients before writing version 2. The `--legacy-objects` flag writes version 1 for a manual backup. Targeted repair still requires an identical source manifest and runs sequentially with single-attempt provider writes.

## Alternatives

Parallel version 1 transfers would still make thousands of small requests. A single full-vault archive would upload the whole archive on each change. Compression at level 1 reduced a local sample from about 589 MB to 518 MB, which alone could not meet the live target. Stable packs and segments let unchanged storage objects be reused.

## Validation

Run the packed backup tests in `plugins/gilberto-core/skills/_lib/tests/test_backup.py` to compare request counts, incremental reuse, byte-verified restore and bounded transfer concurrency. Time a fresh Internxt namespace from backup start through full verified readback. Record an isolated restore and an unchanged incremental run separately. Keep the release blocked until the live gate passes.
