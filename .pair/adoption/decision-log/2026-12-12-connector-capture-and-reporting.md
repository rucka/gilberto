# Decision on connector capture and reporting scope

## Date

2026-12-12

## Status

Active

## Category

Process Decision

## Context

Reddit #68, LinkedIn #133 and Stripe #138 paused in refinement while waiting for product decisions about retention, account scope and weekly reporting.

## Decision

- Reddit starts with one user-selected thread through the approved official API. The vault retains the user-provided URL and their own notes. Do not retain API content, author data or replies. Fail clearly if the thread is unavailable, approval is missing or the API rate limit is reached. See the [Reddit Developer Terms](https://redditinc.com/policies/developer-terms).
- LinkedIn starts with published posts from a managed organization Page using approved API access and the required Page role. The vault retains user-provided post URLs and user-authored notes. Do not archive API payloads or profile data. See the [Posts API](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api) and [storage requirements](https://learn.microsoft.com/en-us/linkedin/marketing/data-storage-requirements).
- Stripe reports net payment proceeds after fees with signed refund and dispute adjustments. Sum the signed `net` values of the matching balance transactions in each currency, excluding transfers, payouts and unrelated adjustments. Count transactions by `created` in the previous complete UTC week, from Monday inclusive to the next Monday exclusive. Label the figure net payment proceeds. See the [Stripe balance transaction contract](https://docs.stripe.com/api/balance_transactions/object).

## Alternatives Considered

- Archiving social content would require lifecycle and deletion handling beyond the first slice.
- Gross payments ignore fees and reversals. The funds-availability date tracks settlement timing.

## Consequences

The social connectors can validate the selected link without expanding the vault's retention obligations for stored API payloads. Stripe totals are reproducible by period and currency.

## Adoption Impact

The issue bodies for #68, #133 and #138 carry these decisions into refinement and acceptance criteria.
