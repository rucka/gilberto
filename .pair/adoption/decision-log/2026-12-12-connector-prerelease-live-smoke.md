# Run live connector smoke tests during prerelease QA

## Date

2026-12-12

## Status

Active

## Category

Process Decision

## Context

Connectors have reproducible connector and vault tests. Their live smoke checks need authenticated provider accounts: Google Calendar #27 (read-only OAuth grant), Slack #64 (authorized profile and thread), Meta #134 (authorized Facebook Page and Page token), Dropbox #136 (disposable file and two credentialed profiles) and Search Console #140 (live OAuth grant).

## Decision

Complete delivery testing with isolated fixtures and the existing CI and PR gates. Run every authenticated provider check (#27, #64, #134, #136, #140) from [prerelease QA #255](https://github.com/rucka/gilberto/issues/255) against the prerelease artifact. Record each result when executed.

## Alternatives Considered

Waiting for live provider setup in each delivery run keeps both reviews parked and duplicates coordination with prerelease QA.

## Consequences

Delivery can proceed to review and merge. The live checks remain open on #255 until they run successfully.

## Adoption Impact

The [testing policy](../tech/way-of-working.md#testing) and issues #27, #64 and #255 record the handoff.
