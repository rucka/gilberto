---
name: utility-internxt-backup
description: Internxt transport for gilberto-process-vault-backup: write and read backup objects through the Internxt CLI WebDAV on 127.0.0.1.
---

# Internxt backup transport

Used by `gilberto-process-vault-backup` (`configure --kind internxt --target default`). Not invoked directly.

Prerequisites, done by the owner in a terminal: `internxt login`, then `internxt webdav enable`. Gilberto stores no Internxt credential. It talks to the CLI's WebDAV on `127.0.0.1:3005` (override `GILBERTO_INTERNXT_PORT`) and trusts only the CLI certificate in `~/.internxt-cli/certs/cert.crt`, with an exact peer-certificate match. Internxt encrypts files end to end.

- Contract: `put|get|exists|list` under `/gilberto-backup/<vault-id>/` in the Drive. Nothing is ever deleted.
- Errors: `auth` (login, WebDAV or certificate), `rate-limit`, `not-found`, `provider` (WebDAV down: run `internxt webdav status`).
- Scheduled runs write here only when the destination has `auto_write: [backup]`; WebDAV must be running at that time.

The transport declares remote verification scope. The repair-only `put_missing` operation makes a single PUT attempt on a hash-matching absent object after the backup process observes absence; it does not retry an ambiguous write. A single writer is required because the server may not enforce conditional PUT. Do not use a local File Provider adapter to claim remote verification.
