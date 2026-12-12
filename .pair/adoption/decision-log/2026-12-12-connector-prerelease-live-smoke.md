# Run live connector smoke tests during prerelease QA

## Date

2026-12-12

## Status

Active

## Category

Process Decision

## Context

Google Calendar #27 and Slack #64 have reproducible connector and vault tests. Their live smoke checks require a Calendar API project with a read-only OAuth grant and an authorized Slack profile and thread.

## Decision

Complete delivery testing with isolated fixtures and the existing CI and PR gates. Run the authenticated provider checks from [prerelease QA #255](https://github.com/rucka/gilberto/issues/255) against the prerelease artifact. Record each result when executed.

## Alternatives Considered

Waiting for live provider setup in each delivery run keeps both reviews parked and duplicates coordination with prerelease QA.

## Consequences

Delivery can proceed to review and merge. The live checks remain open on #255 until they run successfully.

## Adoption Impact

The [testing policy](../tech/way-of-working.md#testing) and issues #27, #64 and #255 record the handoff.
