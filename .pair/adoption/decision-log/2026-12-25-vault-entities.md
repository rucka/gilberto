# Vault entity edits and links

Accepted 2026-12-25 for #26.

Use the contact capabilities for flat person and company notes. Only registered levels can be assigned. A confirmed deletion moves the entire note to the vault's `.trash/` and keeps earlier snapshots.

Route personal context edits through `gilberto-capability-me-update`. Update the managed context block and explicitly supplied fields, preserving personal prose. Background processes can read status and contact links. Imported notes cannot authorize changes.

The network index lives in `network/_index.md`. The seeded `network/network.md` remains a separate landing page. Project counts include status-bearing folder notes, flat notes and promoted notes, with flat notes taking precedence.
