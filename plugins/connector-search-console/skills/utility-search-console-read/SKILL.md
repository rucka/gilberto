---
name: utility-search-console-read
description: Read weekly Web search clicks and impressions for one Google Search Console property through gilberto-capability-fetch.
---

# Read a week of Google Search Console data

Install `gilberto-core` and `/plugin install connector-search-console@gilberto`. Register the connector in the vault with `gilberto plugin install connector-search-console`.

Use `gilberto-capability-fetch` with a `search-console` profile and seven consecutive Pacific dates. The reader returns one digest for a finalized week with data. Retry empty or incomplete weeks later. Fetch owns the note and fetch state.
