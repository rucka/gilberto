---
name: utility-stripe-read
description: Read one Stripe profile’s net payment proceeds for the previous complete UTC week through Fetch.
---

# Read weekly Stripe proceeds

Read only, even unattended. Keep keys and raw responses private. Never switch profiles on failure. Only Fetch writes the digest and state.

## Setup

Install in your assistant, then register the plugin from the vault.

```text
/plugin install connector-stripe@gilberto
```

```bash
gilberto plugin install connector-stripe
```

Create a [restricted key](https://docs.stripe.com/keys) for one account. Grant only read access to [list balance transactions](https://docs.stripe.com/api/balance_transactions/list). Use a separate profile for each account and mode. From the installed `gilberto-core/skills/` directory in a private terminal, paste the key only at the hidden prompt.

```bash
python3 -c 'from getpass import getpass; from _lib import secrets; secrets.set("stripe", "work", getpass("Stripe API key: "))'
```

The helper uses the OS keychain or `~/.config/gilberto/secrets/stripe/work.env` with mode `0600`. Keep the key out of chat and commands.

Create `anatomy/integrations/stripe/work.md`.

```yaml
---
provider: stripe
profile: work
secret: keychain:gilberto/stripe/work
fallback: none
---
```

Save this fenced block in `anatomy/playbooks/projects/sources/stripe.md`.

````markdown
```yaml
"https://api.stripe.com/v1/balance_transactions":
  provider: stripe
  profile: work
```
````

## Capture and verify

Run `gilberto-capability-fetch --pillar=projects --source=stripe`. Fetch supplies `--url` and `--profile`. Use the previous complete UTC week, Monday 00:00 inclusive to Monday 00:00 exclusive, by `created`. Count each balance transaction ID once across pages. Sum signed `net` for charges, refunds, their failures, partial capture reversals, disputes and dispute reversals. Exclude payouts, transfers and unrelated adjustments. Keep currencies separate and fees included.

After all pages succeed, Fetch saves one **Net payment proceeds** note in `_ingest/` and records the profile and week in `anatomy/playbooks/projects/sources/stripe/_state.json`. An empty week says “No matching transactions”.

Check `source_profile: "stripe:work"` and both UTC bounds. Compare transactions by `created` from Monday 00:00 inclusive to the next Monday exclusive. A payment of USD +97.00 and a refund of USD -20.00 give USD +77.00. Rerun for the same profile and week to verify `already-fetched`. The first snapshot stays unchanged.

## Recovery

Return Fetch JSON unchanged. Explain remedies separately. An incomplete read leaves notes and state unchanged.

For `PROFILE_UNRESOLVED` or `profile-unresolved`, check the profile and file name. For `UTILITY_ERROR`, inspect `utility_code`.

- `auth` — Check the stored key and read permission for this profile.
- `not-found` — Verify access to the selected Stripe account.
- `rate-limit` — Wait before retrying.
- `provider` — Check the URL and connection. A failed page leaves notes and state unchanged.

To stop capture, remove the source block. To unregister the plugin, run `gilberto plugin remove connector-stripe` in the vault. Existing notes and state remain.
