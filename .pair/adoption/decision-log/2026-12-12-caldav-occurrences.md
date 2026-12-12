# CalDAV occurrence expansion

## Date

2026-12-12

## Status

Active

## Category

Library Choice

## Context

For #69 a CalDAV collection can return recurring series with exceptions, floating times and time zones. Journey needs a complete list for one local day.

## Decision

Use `icalendar==7.3.3` to parse resources and `recurring-ical-events==3.10.3` to expand occurrences inside the optional connector. Pass only normalized items to Journey under [ADR-0003](../tech/adr/0003-connector-plugins.md).

## Alternatives Considered

- Server expansion depends on provider support and can lose the original recurrence identity.
- A handwritten parser would need its own handling of folded properties, time zones and recurrence rules.

## Consequences

CalDAV users install two Python dependencies. Pin the same versions in the skill test harness and exercise exceptions and local day boundaries before upgrades. Core stays provider independent.

## Adoption Impact

Added both libraries under External Integrations in [the technology stack](../tech/tech-stack.md).
