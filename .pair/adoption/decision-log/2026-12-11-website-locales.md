# Decision: Static website locales

## Date

2026-12-11

## Status

Active

## Category

Convention Adoption

## Context

Story #254 adds four languages to the site while preserving the published English URLs and the Cloudflare Pages static deploy.

## Decision

Export Italian, Spanish, German and French below their locale prefixes. Use the same slug in every locale. Serve marked English content for pages awaiting translation. Keep translation files alongside the documentation collection and track their English source revisions during CI.

## Alternatives Considered

- Browser-language redirects would change the behavior of shared English links.
- Duplicating English files into untranslated locales would create copies to maintain.

## Consequences

Readers can share a stable URL and choose a language on each page. CI reports coverage and source changes so maintainers can review translations in batches.

## Adoption Impact

`apps/website/README.md` documents the translation, review and publication workflow.
