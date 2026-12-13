---
name: utility-reddit-read
description: Confirm one Reddit thread through the official API and keep its link for gilberto-capability-fetch.
---

# Keep a link to a Reddit thread

Use `gilberto-capability-fetch` with one public thread link and one Reddit profile. The reader asks the official Reddit Data API to confirm the thread ID and community, then Fetch saves only your link with space for your notes. Titles, authors, bodies, replies and tokens are never kept. Read only, including unattended runs. Never scrape, vote, post or switch profiles.

## Set up one profile

1. Install `gilberto-core` and `/plugin install connector-social@gilberto` in the assistant. From the vault run `gilberto plugin install connector-social`.
2. Register a **script** app at [reddit.com/prefs/apps](https://www.reddit.com/prefs/apps) under the [Developer Terms](https://redditinc.com/policies/developer-terms) and wait for API approval. Note the client ID (under the app name) and the client secret.
3. From the installed `gilberto-core/skills` directory, in a private terminal, store `client_id:client_secret`. Keep it out of chat, arguments, logs and vault files.

```bash
python3 -c 'from getpass import getpass; from _lib import secrets; secrets.set("reddit", "research", getpass("client_id:client_secret: "))'
```

Save only this reference in `anatomy/integrations/reddit/research.md`. `accounts` is the Reddit username used in the User-Agent.

```yaml
---
provider: reddit
profile: research
secret: keychain:gilberto/reddit/research
accounts: [your_username]
scopes: [read]
fallback: none
---
```

## Capture and verify

Save the fenced block in `anatomy/playbooks/work/sources/reddit.md`. The key is the thread link.

````markdown
```yaml
"https://www.reddit.com/r/python/comments/1abc2d/title/":
  provider: reddit
  profile: research
```
````

Supported links are HTTPS `reddit.com`, `www.`, `old.` or `new.` `/r/<community>/comments/<id>` and `redd.it/<id>`. Share links (`/s/`), userinfo, ports and other hosts are rejected locally.

Run `gilberto-capability-fetch --pillar=work --source=reddit`. Open the saved link in `_ingest/` and confirm the intended thread. Add notes under `## Notes`, then repeat: Fetch reports `already-fetched` and keeps your edits.

## Recovery

Return Fetch JSON unchanged and explain the remedy separately.

- `PROFILE_UNRESOLVED` / `profile-unresolved` — Create the profile file and store the client ID and secret for it.
- `auth` — Check the client ID, secret, username and approval, then store them again.
- `not-found` — The thread is missing, removed, private or in a restricted community.
- `rate-limit` — Wait before retrying. Retries are bounded.
- `provider` — Check the link, connectivity and that it points to the same thread and community.

Remove the source block to stop capture. To unregister the connector, remove its other sources first and run `gilberto plugin remove connector-social`. Keep notes and state.
