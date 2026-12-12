# Enable the Pair solo-maintainer approval path

## Date

2026-12-12

## Status

Active

## Category

Process Decision

## Context

GitHub lists one human account with write access to this repository. GitHub rejects approving reviews from the PR author. Pair stopped at approval for CalDAV PR #281 after the review and CI passed.

## Decision

Set the repository Actions variable `PAIR_SOLO_APPROVAL_TOKEN` to `true`. Use Pair's approval command through the authenticated maintainer when authorized. Pair binds approval to the reviewed PR head. Review and CI remain required.

## Alternatives Considered

A second maintainer could submit an independent approving review. The repository currently has one maintainer.

## Consequences

The recorded action is maintainer approval. It carries the current PR head and loses effect when that head changes. Revisit the setting when a second maintainer gains write access.

## Adoption Impact

The [merge strategy](../tech/way-of-working.md#merge-strategy) records the approval path. The repository Actions variable holds the opt-in.
