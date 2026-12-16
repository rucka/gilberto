---
name: utility-google-backup
description: Google Drive transport for gilberto-process-vault-backup: write and read backup objects with the drive.file scope.
---

# Google Drive backup transport

Used by `gilberto-process-vault-backup` (`configure --kind google --target <profile>`). Not invoked directly.

Register a dedicated write profile `<profile>-backup` (JSON `{"client_id": "...", "client_secret": "...", "refresh_token": "...", "scopes": ["https://www.googleapis.com/auth/drive.file"]}`) in the keychain, never in the vault or in chat: store it with `_lib/secrets.set("google", "<profile>-backup", ...)` or move it between machines with `utility-secrets-export` / `utility-secrets-import`.

Authorize only `drive.file`: Gilberto sees just the files and folders it created, never the rest of the Drive. The profile is refused if it carries any other scope.

- Contract: `put|get|exists|list` under the Drive folder `gilberto-backup/<vault-id>/`. Nothing is ever deleted.
- Errors: `auth` (re-authorize the profile), `rate-limit` (retried, then reported), `not-found`, `provider` (network or service).
- Scheduled runs write here only when the destination has `auto_write: [backup]`.
