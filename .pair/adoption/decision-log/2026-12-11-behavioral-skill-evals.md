# Behavioral skill evals

## Date

2026-12-11

## Status

Active

## Context

Skill scripts have deterministic tests. Routing and responses to vault state
also need coverage across model runs.

## Decision

Pilot ingest and reflect suites beside their skills. Use Claude Code's plugin
eval runner locally with synthetic vault snapshots, Haiku for agent responses,
Sonnet for judgment, three runs and a configurable USD 5 budget per invocation.
Score both behavior and routing. Validate the definitions in CI and exclude them
from the npm package.

## Consequences

CI needs no model credentials. Model scores are statistical and contributors
can reproduce them from the local JSON and HTML reports.
