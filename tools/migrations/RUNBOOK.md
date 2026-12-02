# Import runbook

## Sources

Config key `sources` (optional; absent or empty = no-op success):

```yaml
sources:
  - type: rss # v1 connectors: rss, atom, youtube, http
    url: https://example.com/feed.xml
    cadence: daily # realtime | hourly | daily | weekly | monthly
    target_topic: ai-news # must be listed in config `topics`
    contributor: core # optional, default core
```

- Registered via `mechanic-forge-source` into `anatomy/playbooks/intelligence/sources/<contributor>.md`; the import never writes there directly.
- Registers only; never contacts the source.
- Idempotent: a normalized url already registered is skipped, no write.
- `--dry-run`: report lists sources to register/skip; nothing written.
- Other forge types (e.g. `oura`, `caldav`) and unlisted ones (e.g. `telegram`) have no v1 connector: not registered, reported `manual _ingest/ only`.
- Per-entry errors: `INVALID_ENTRY` (non-object entry), `INVALID_TYPE`, `INVALID_URL` (credentials included), `INVALID_CADENCE`, `INVALID_SLUG`, `UNKNOWN_TOPIC`. Other entries continue; exit code 1.
- Keep owner URLs and paths out of the repo: config lives in the private vault.

## Re-auth

Registration needs no credentials. When a fetch reports an auth failure for a registered source:

1. Renew the credential with the connector's own setup (see `docs/concepts/connectors`); never put it in the config or a source URL.
2. Re-run the import with `--dry-run`: the source must show as `skip` (already registered).
3. Trigger a fetch for that source and confirm it succeeds.
