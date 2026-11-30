# Plugin manifest

Each plugin ships `.claude-plugin/plugin.json`. Anthropic keys stay top-level; gilberto fields live under the single `gilberto` key (strict: unknown keys rejected). Paths are relative to the plugin dir.

| Key                      | Type                    | Notes                                                                          |
| ------------------------ | ----------------------- | ------------------------------------------------------------------------------ |
| `name`, `description`    | string, required        |                                                                                |
| `author`                 | `{ name }`, optional    |                                                                                |
| `skills`                 | string[], default `[]`  | skill dirs; no duplicate name/path; each must exist                            |
| `gilberto.skills`        | string[], optional      | extra skill dirs; validated with `skills` (no duplicates, must exist, symlinks resolved inside plugin dir) |
| `gilberto.kind`          | enum: core, pillar, connector | required                                                                       |
| `gilberto.pillar`        | string                  | required iff `kind` is `pillar`, forbidden otherwise                           |
| `gilberto.playbooks`     | `{ "<domain>/<event>": path }` | domain ∈ `ingest structure surface act reflect next` (else `invalid playbook domain`); event is a slug `[a-z0-9][a-z0-9-]{0,63}` (lowercase, digits, hyphen; max 64; else `invalid playbook key`); only `kind: pillar`; installed to `anatomy/playbooks/<domain>/<event>/<plugin-name>.md`; plugin name `core` is reserved |
| `gilberto.templates`, `processes`, `capabilities` | string[] | optional                                                      |
| `gilberto.preferences`   | string                  | optional; file of `## <Section>` blocks (no `<!-- plugin:` markers), merged on install — see Preferences |
| `gilberto.routes`        | `{ key: value }`        | optional                                                                       |

Validation (`validateManifest(dir)`, pure): schema → duplicate skill → pillar mismatch → skills paths exist.

## Preferences

`install` appends each `## <Section>` of the preferences file to the end of the same section of `anatomy/preferences.md` (section created at file end if missing), wrapped in `<!-- plugin:<name> -->` … `<!-- /plugin:<name> -->`. `disable` cuts the blocks into the stash `anatomy/.plugins/<name>/`; `enable` re-inserts them; `remove` deletes them. Do not edit the markers. The registry `anatomy/plugins.md` has columns `Plugin | Version | Installed | Enabled` (`yes`/`no`); legacy 3-column registries read as enabled and upgrade on first write.

## Example

```json
{
  "name": "pulse-health-tracking",
  "description": "Health tracking for the pulse pillar.",
  "author": { "name": "rucka" },
  "skills": ["./skills/pulse-capability-log"],
  "gilberto": {
    "kind": "pillar",
    "pillar": "pulse",
    "templates": ["./templates/pulse"],
    "playbooks": { "surface/morning-briefing": "./playbooks/health.md" },
    "preferences": "./preferences.md",
    "routes": { "health": "pulse" }
  }
}
```
