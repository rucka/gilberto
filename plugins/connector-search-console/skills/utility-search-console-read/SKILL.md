---
name: utility-search-console-read
description: Read weekly Web search clicks and impressions for one Google Search Console property through gilberto-capability-fetch.
---

# Read a week of Google Search Console data

Fetch saves a Markdown digest in `_ingest/` for each finalized week with data. Each profile uses its own Google account. Never change accounts on failure or request credentials in chat.

## Install

In Claude Code run `/plugin marketplace add rucka/gilberto`, then `/plugin install gilberto-core@gilberto` and `/plugin install connector-search-console@gilberto`. In an isolated vault, run the following with Python 3.11+ and the actual installed core skills directory.

```bash
export GILBERTO_ROOT="$PWD"
export GILBERTO_CORE_SKILLS=/path/to/gilberto-core/skills
gilberto plugin install connector-search-console
```

Create `anatomy/integrations/search-console/work.md` with the following frontmatter. Use the same profile name throughout.

```yaml
---
type: integration
provider: search-console
profile: work
secret: keychain:gilberto/search-console/work
fallback: none
---
```

## Authorize once

[Enable the Search Console API](https://console.cloud.google.com/apis/library/searchconsole.googleapis.com) in a Google Cloud project. Configure OAuth consent and a [desktop client](https://developers.google.com/identity/protocols/oauth2/native-app). Save the client JSON privately at `~/.config/gilberto/search-console-client.json`, outside the vault. Sign in with an account that can view the property and grant only [read-only access](https://developers.google.com/webmaster-tools/v1/how-tos/authorizing).

Run this yourself locally, outside the assistant. The setup helper needs a browser and a temporary Python environment. It replaces the profile's secret in the OS keychain or Gilberto's private fallback file under `~/.config/gilberto/secrets/search-console/` (mode 0600). Keep both outside the vault. Fetch itself needs only Python and core.

```bash
python3 -m venv "$HOME/.venvs/gilberto-search-console"
source "$HOME/.venvs/gilberto-search-console/bin/activate"
python -m pip install google-auth-oauthlib
PYTHONPATH="$GILBERTO_CORE_SKILLS" python - <<'PY'
import json
from pathlib import Path
from google_auth_oauthlib.flow import InstalledAppFlow
from _lib import secrets

scope = "https://www.googleapis.com/auth/webmasters.readonly"
client = Path.home() / ".config/gilberto/search-console-client.json"
flow = InstalledAppFlow.from_client_secrets_file(str(client), scopes=[scope])
creds = flow.run_local_server(port=0, prompt="consent", authorization_prompt_message=None)
if not creds.refresh_token or set(creds.granted_scopes or creds.scopes or []) != {scope}:
    raise SystemExit("Check the account and read-only grant.")
secrets.set("search-console", "work", json.dumps({
    "client_id": creds.client_id, "client_secret": creds.client_secret,
    "refresh_token": creds.refresh_token, "scopes": [scope],
}))
PY
```

### Alternative: reuse a Google service account

Use a **separate** integration profile (for example `stella`), so it cannot replace or fall back to another OAuth account. In Google Search Console, grant the service account only the permissions it needs on the exact property. The reader always requests `webmasters.readonly` and does not impersonate a Workspace user.

Service account profiles work on macOS and Linux only (Windows: use an OAuth profile). Keep the existing Google service account JSON in a private local location outside the vault, owned by the account running Fetch, with permissions `0600`. Do not copy the JSON into the vault, Git, chat, logs, or backups. Install the optional Google auth library in the same Python environment that runs Fetch. Store **only the local path and exact property binding** in the profile's secret using the core helper. Example:

```bash
python3 -m pip install 'google-auth[requests]>=2,<3'
PYTHONPATH="$GILBERTO_CORE_SKILLS" python3 - <<'PYDOC'
import json
from pathlib import Path
from _lib import secrets

secrets.set("search-console", "stella", json.dumps({
    "type": "service_account",
    "credential_file": str(Path.home() / "private/search-console-service-account.json"),
    "property": "sc-domain:example.org",
}))
PYDOC
```

Set `profile: stella` on the source entry. The path is specific to the machine running Fetch; a different machine requires its own setup. A different property, missing private file, revoked access, or wrong credentials stop the read without falling back to OAuth. Existing OAuth profiles need no changes.

## Select a week

Create `anatomy/playbooks/intelligence/sources/search.md` with a fenced YAML block. Keep the key double-quoted. Separate the property, start and end with vertical bars. Copy the exact [Search Analytics property](https://developers.google.com/webmaster-tools/v1/searchanalytics/query), such as `sc-domain:example.org` or `https://www.example.org/news/`. Use seven consecutive Pacific calendar dates, both endpoints included. Future dates are invalid.

````markdown
```yaml
"sc-domain:example.org|2025-03-06|2025-03-12":
  provider: search-console
  profile: work
```
````

An explicit `profile` wins. If omitted, fetch walks up from the entry's `target` (defaulting to the pillar) for the nearest folder note with `connectors: {search-console: work}`. Next it checks `search-console: work` under `## Integrations` in `anatomy/preferences.md`. Without a match, it stops.

## Fetch and verify

```bash
GILBERTO_UNATTENDED=1 python3 "$GILBERTO_CORE_SKILLS/gilberto-capability-fetch/script.py" --pillar=intelligence --source=search
```

Choose two finalized weeks with data. For each week run twice. Compare the first note in `_ingest/search-*.md` with the same property's Search Console Performance report, Web search, exact dates and no filters. Expect the property, inclusive dates, clicks and impressions (including zeros) and `source_profile` of `search-console:work`. On replay expect `already-fetched` and identical bytes. Keep only sanitized pass/fail evidence. The first snapshot stays intact even if Google later revises counts.

- Empty or incomplete results write nothing. Retry later. Missing days in a finalized week contribute zero.
- For `PROFILE_UNRESOLVED` or `profile-unresolved`, check the binding, profile file and matching keychain reference.
- For `auth`, name the property and check permissions for this profile. Renew its read-only grant if expired. Never switch accounts.
- For `not-found`, check the property spelling and trailing slash. For `rate-limit`, wait for quota. For `provider`, verify the key, dates and connection before retrying.
- To stop importing, remove the entry from the source file. Leave the notes and `search/_state.json` intact.
