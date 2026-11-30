---
'gilberto': minor
'@foomakers/gilberto-vault-bootstrap': minor
---

`gilberto-process-structure`: STRUCTURE step after ingest — runs the `structure/<pillar>-ingested` playbook (archive, archive-source, refresh-index once per run); ingest invokes it after archiving; fresh vaults seed the playbook, template `intelligence/note` and source `ingest`.
