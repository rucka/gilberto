---
name: utility-dropbox-backup
description: Dropbox transport for gilberto-process-vault-backup: write and read backup objects inside the app folder.
---

# Dropbox backup transport

Used by `gilberto-process-vault-backup` (`configure --kind dropbox --target <profile>`). Not invoked directly.

Register a dedicated write profile `<profile>-backup` (JSON `{"app_key": "...", "refresh_token": "..."}`) in the keychain, never in the vault or in chat: store it with `_lib/secrets.set("dropbox", "<profile>-backup", ...)` or move it between machines with `utility-secrets-export` / `utility-secrets-import`.

Create a Dropbox app with **App folder** access (not Full Dropbox) and exactly these scopes: `files.content.read`, `files.content.write`, `files.metadata.read`. The transport checks existence and lists snapshots with metadata calls, so without `files.metadata.read` backup, replay and snapshot listing fail with `auth`. For an app created earlier, enable the missing scope in the app's Permissions tab, submit, then authorize again to get a new refresh token and re-register the profile: an existing authorization does not gain the scope. Gilberto refreshes short-lived access tokens itself; they stay in memory.

- Contract: `put|get|exists|list` under `/gilberto-backup/<vault-id>/` in the app folder. Nothing is ever deleted.
- Errors: `auth` (re-authorize the profile), `rate-limit` (retried, then reported), `not-found`, `provider` (network or service).
- Scheduled runs write here only when the destination has `auto_write: [backup]`.
