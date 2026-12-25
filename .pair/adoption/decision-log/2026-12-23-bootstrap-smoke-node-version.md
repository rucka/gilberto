# Bootstrap smoke Node version

## Decision

Run the bootstrap smoke matrix on Node 22 across Linux and macOS. Keep the
Windows smoke on Node 22. Node 24 remains allowed by the package engine range,
but is no longer covered by this smoke matrix.

## Context

The project uses Node 22 as its baseline. GitHub macOS runner capacity blocked
the additional Node 24 smoke job; the maintainer chose to retain Node 22 coverage.
