# gilberto

## 0.1.0-pre.3

### Minor Changes

- [#162](https://github.com/rucka/gilberto/pull/162) [`a8cd2bf`](https://github.com/rucka/gilberto/commit/a8cd2bf52adea092b243688844941dcca5c2758e) Thanks [@rucka](https://github.com/rucka)! - `gilberto plugin update [name] [--dry-run]`: refresh plugin contributions and templates from the recorded source; files and preferences you edited are kept and the upstream copy is written to `anatomy/.plugins/<name>.upstream/` (fork-on-write). `install` now records `source` and a preferences hash; `remove` clears `.upstream/`.

- [#163](https://github.com/rucka/gilberto/pull/163) [`e2a13dc`](https://github.com/rucka/gilberto/commit/e2a13dc5207c0babc1b85f5b01ef9dcf7d2c4b1c) Thanks [@rucka](https://github.com/rucka)! - New skill `gilberto-capability-intelligence-summarize`: read-only summary of intelligence entities created/updated in a date window (`--since`/`--until`, default today). `script.py` emits JSON grouped topic → source; the agent writes one narrative paragraph per topic with `[[intelligence/<t>/<s>/<e>|<e>]]` citations. Entity discovery moved from refresh-index to `_lib/intelligence.py` (no behaviour change).

- [#171](https://github.com/rucka/gilberto/pull/171) [`6ebc25a`](https://github.com/rucka/gilberto/commit/6ebc25af980fc877bf9275b5b57c5e54d7e656ff) Thanks [@rucka](https://github.com/rucka)! - Add `gilberto-process-reflect day`: consolidates the day into a managed `<!-- gilberto:day-summary -->` block in the day note `## Summary` (entities as wikilinks, idempotent, lock-guarded), runs the EVOLVE check, ships `activate.py` for the `reflect-day` launchd job and seeds `anatomy/playbooks/reflect/day/core.md`.

- [#169](https://github.com/rucka/gilberto/pull/169) [`26e9638`](https://github.com/rucka/gilberto/commit/26e9638edb80a05ba2b1f70059140d19a3c38aee) Thanks [@rucka](https://github.com/rucka)! - Add `gilberto-process-capture`: PreCompact hook snapshots session observations into today's day note `## Journal` (per-session managed block, per-session cursor, idempotent).

- [#282](https://github.com/rucka/gilberto/pull/282) [`2d4b429`](https://github.com/rucka/gilberto/commit/2d4b429cb21ef762436f56f936ee359919e68a02) Thanks [@rucka](https://github.com/rucka)! - Add `connector-substack` to capture public RSS posts and excerpts as Markdown with the original publication date and link. Fetch skips previously imported posts.

- [#294](https://github.com/rucka/gilberto/pull/294) [`1b38bee`](https://github.com/rucka/gilberto/commit/1b38beeac6dbc46128d1eb40ae13cc1353656811) Thanks [@rucka](https://github.com/rucka)! - Keep a link to a published LinkedIn Page post with `connector-social`. The reader confirms the post belongs to your Page and is published. Fetch saves the link with space for your notes and keeps your edits.

- [#288](https://github.com/rucka/gilberto/pull/288) [`2e7916b`](https://github.com/rucka/gilberto/commit/2e7916b08bb96ca4f67cc36c308062c02ce16aab) Thanks [@rucka](https://github.com/rucka)! - Capture published posts from a managed Facebook Page as linked Markdown notes with the optional `connector-social` plugin. Fetch preserves edits when you run it again.

- [#289](https://github.com/rucka/gilberto/pull/289) [`77d119d`](https://github.com/rucka/gilberto/commit/77d119d32ad251d1a326bbda6a7fb5b0e42d971f) Thanks [@rucka](https://github.com/rucka)! - Capture issue titles, states and links from a Linear project with `connector-linear`. Fetch saves each new revision once and preserves earlier notes.

- [#292](https://github.com/rucka/gilberto/pull/292) [`e5e8303`](https://github.com/rucka/gilberto/commit/e5e830382a104f68d34939aef5bf50470b3505b7) Thanks [@rucka](https://github.com/rucka)! - Capture a shared Dropbox Markdown or text file through a private profile alias. Fetch saves each distinct version once and keeps earlier notes.

- [#298](https://github.com/rucka/gilberto/pull/298) [`1511f8c`](https://github.com/rucka/gilberto/commit/1511f8cba1d2087e57f26bf050e10f02ac7a7ea0) Thanks [@rucka](https://github.com/rucka)! - Capture a weekly KPI digest from one saved PostHog insight with the optional `connector-analytics` plugin. Each profile, insight and week keeps its first snapshot.

- [#293](https://github.com/rucka/gilberto/pull/293) [`03eb7fa`](https://github.com/rucka/gilberto/commit/03eb7faadc0bbf9b6ec18bf70f51d68fef3c606b) Thanks [@rucka](https://github.com/rucka)! - Use `connector-stripe` with Fetch to save last week's net payment proceeds by currency. Each Stripe profile keeps one snapshot per complete UTC week.

- [#291](https://github.com/rucka/gilberto/pull/291) [`794faed`](https://github.com/rucka/gilberto/commit/794faed2bbf3b9fe877211424f7b1828e1397a53) Thanks [@rucka](https://github.com/rucka)! - Capture a completed ActiveCampaign campaign’s lifetime results with the optional `connector-email-marketing` plugin. Each account profile keeps its first snapshot.

- [#290](https://github.com/rucka/gilberto/pull/290) [`77a3c7b`](https://github.com/rucka/gilberto/commit/77a3c7b39240a421ff0f5f6bac69c28cecbb509c) Thanks [@rucka](https://github.com/rucka)! - Add the optional Search Console connector. Fetch saves weekly Web clicks and impressions for one property and preserves existing notes on replay.

- [#184](https://github.com/rucka/gilberto/pull/184) [`f1e94dd`](https://github.com/rucka/gilberto/commit/f1e94ddf9f5e49fd1e1e55a618c7f929b0e84408) Thanks [@rucka](https://github.com/rucka)! - `utility-classify-medical`: classify medical PDFs (blood-work, imaging, prescription, lab-report, other) with deterministic IT/EN heuristics; JSON with confidence, exam date, lab name; low confidence/tie/no-text → `other` + `.classification.json` sidecar.

- [#183](https://github.com/rucka/gilberto/pull/183) [`225c2da`](https://github.com/rucka/gilberto/commit/225c2da5248afa0a87cc97c0ff38913b9a9bddd4) Thanks [@rucka](https://github.com/rucka)! - Add `gilberto-capability-pulse-archive`: entity at `pulse/<sub>/<entity>.md`, sub routed by classification from `anatomy/playbooks/pulse/sources/`, idempotent, CONFLICT, low-confidence/unknown sub → sidecar proposal or `_uncategorized`, ingest dispatch (`--pillar=pulse`).

- [#186](https://github.com/rucka/gilberto/pull/186) [`6cf3c5c`](https://github.com/rucka/gilberto/commit/6cf3c5c4b3983ebabbb4032cef80f9326f386487) Thanks [@rucka](https://github.com/rucka)! - Add `gilberto-capability-pulse-refresh-index`: deterministic `pulse/pulse.md` and `pulse/<sub>/<sub>.md` managed-block indexes (idempotent, hash-skip, atomic with rollback).

- [#185](https://github.com/rucka/gilberto/pull/185) [`edfce37`](https://github.com/rucka/gilberto/commit/edfce374c57006d0420606759c5ccb83ab60d31e) Thanks [@rucka](https://github.com/rucka)! - Add `gilberto-capability-pulse-summarize`: read-only select of pulse entities created/updated in a window (default today), grouped by sub, `medical`/`sensitive` entities redacted in the script (no body), narrative contract in `SKILL.md`, `_no new pulse_` when empty.

- [#201](https://github.com/rucka/gilberto/pull/201) [`818936c`](https://github.com/rucka/gilberto/commit/818936c1e93dbaf938800fb7ce1b4f017a52bd59) Thanks [@rucka](https://github.com/rucka)! - Add `gilberto-capability-projects-archive`: entity at `projects/<sub>/<entity>.md`, sub routed by classification from `anatomy/playbooks/projects/sources/`, idempotent, CONFLICT, low-confidence/unknown sub → sidecar proposal or `_uncategorized`, ingest dispatch (`--pillar=projects`).

- [#202](https://github.com/rucka/gilberto/pull/202) [`c0f8561`](https://github.com/rucka/gilberto/commit/c0f85618b4ffaeb3d73bbe1f11a7e224b4632506) Thanks [@rucka](https://github.com/rucka)! - Add `gilberto-process-act`: confirm-before-execute. `plan` renders the intention (nothing runs); `run --confirmed=yes` dispatches to the named utility, anything else declines; every outcome traced idempotently in the day note `## Actions`.

- [#204](https://github.com/rucka/gilberto/pull/204) [`6827a01`](https://github.com/rucka/gilberto/commit/6827a013c851b53cccfb29ae26447e7866328de6) Thanks [@rucka](https://github.com/rucka)! - Add `gilberto-capability-projects-refresh-index`: deterministic `projects/projects.md` and `projects/<sub>/<sub>.md` managed-block indexes (idempotent, hash-skip, atomic with rollback); run once at `finish` by `gilberto-process-structure`.

- [#205](https://github.com/rucka/gilberto/pull/205) [`d683a9c`](https://github.com/rucka/gilberto/commit/d683a9c8ce170a065618cda44a732989c598b711) Thanks [@rucka](https://github.com/rucka)! - Add `gilberto-capability-projects-summarize`: read-only select of projects entities created/updated in a window (default today), grouped by sub with frontmatter `status`, no redaction, narrative contract in `SKILL.md`, `_no new projects_` when empty.

- [#206](https://github.com/rucka/gilberto/pull/206) [`d37d3f6`](https://github.com/rucka/gilberto/commit/d37d3f6dee9a3dc480ace8f53cca341e9e8d1fea) Thanks [@rucka](https://github.com/rucka)! - `gilberto-process-act` sends Slack messages via `utility-slack-send`: validated `{channel, text, thread?}`, plan preview, `rate-limit` retry (3 attempts), unattended guard (pending task in `journey/tasks.md`), message ref traced without token.

- [#200](https://github.com/rucka/gilberto/pull/200) [`c1ad059`](https://github.com/rucka/gilberto/commit/c1ad0593b7b13169e979324006dc970a3daaa85b) Thanks [@rucka](https://github.com/rucka)! - Add `projects-editorial` plugin with `projects-editorial-capability-linkedin-ingest`: LinkedIn engagement data (connector-social output or `_ingest/` export) normalised to one idempotent schema, no scraping.

- [#207](https://github.com/rucka/gilberto/pull/207) [`442a162`](https://github.com/rucka/gilberto/commit/442a162d54021669dcb527d64f5adea6ac72ee4f) Thanks [@rucka](https://github.com/rucka)! - `gilberto-process-act` creates Gmail drafts via `utility-gmail-write` (draft only, never sent): validated `{to, subject, body, cc?, bcc?}`, plan preview, `rate-limit` retry (3 attempts), unattended guard (pending task, no body), draft id traced without recipients, subject, body or token.

- [#209](https://github.com/rucka/gilberto/pull/209) [`78cde4c`](https://github.com/rucka/gilberto/commit/78cde4c49549c49bd04e275eac0fd771963c5200) Thanks [@rucka](https://github.com/rucka)! - Add `gilberto-process-next`: on-demand next-step navigator ranking open tasks, recent day-note todos and pending EVOLVE proposals; the user picks one (read-only).

- [#210](https://github.com/rucka/gilberto/pull/210) [`14cf8ff`](https://github.com/rucka/gilberto/commit/14cf8ffcb719eaf9c379468eb17dbc43f1cac898) Thanks [@rucka](https://github.com/rucka)! - Surface (`weekly`, `pre-meeting`, `on-demand`) and reflect `day` end interactive runs with a one-line offer to hand a user-stated action to `/gilberto-process-act`; unattended runs, empty results and missing ACT get no offer.

- [#211](https://github.com/rucka/gilberto/pull/211) [`eb5c922`](https://github.com/rucka/gilberto/commit/eb5c922c4e2ebeeb55f5cce67a63a731645e5e11) Thanks [@rucka](https://github.com/rucka)! - `gilberto-process-act` reads opt-in auto-confirm rules from `anatomy/preferences.md` (`## Thresholds`/`## Soglie` `act-auto-confirm: <utility>[/<action>]`, `## Silence` `act:<utility>[/<action>]`): a matching intention runs without `--confirmed`, traced ` — auto: <source>`; `plan` adds `confirmation: required|auto` + `rule`. Explicit answers and the unattended guard still win; invalid or unreadable rules fail closed.

- [#269](https://github.com/rucka/gilberto/pull/269) [`3ebb883`](https://github.com/rucka/gilberto/commit/3ebb88343135505aebda0e9a1208f30aca5a211d) Thanks [@rucka](https://github.com/rucka)! - Add `connector-internxt` to capture a Markdown or text document from Internxt Drive through the local WebDAV server.

- [#277](https://github.com/rucka/gilberto/pull/277) [`614a4a2`](https://github.com/rucka/gilberto/commit/614a4a28b8ba178b7fbebb9196832c2b46e23154) Thanks [@rucka](https://github.com/rucka)! - Add `connector-google` to refresh a daily Journey agenda from a read-only Google Calendar profile while preserving manual entries.

- [#278](https://github.com/rucka/gilberto/pull/278) [`005d8fc`](https://github.com/rucka/gilberto/commit/005d8fc55bcd56ed46d106161a64fa33133945a7) Thanks [@rucka](https://github.com/rucka)! - Capture a Slack channel thread from its link with the optional `connector-slack` plugin. Fetch saves one Markdown note and preserves edits on retry.

- [#287](https://github.com/rucka/gilberto/pull/287) [`037984d`](https://github.com/rucka/gilberto/commit/037984d4a9704db2b5eaaf514d49c506d1a04a7b) Thanks [@rucka](https://github.com/rucka)! - Capture a shared Notion page with the optional `connector-notion` plugin. Fetch saves a brief summary and link in the profile’s scope and preserves local edits on repeat captures.

- [#285](https://github.com/rucka/gilberto/pull/285) [`c2a808d`](https://github.com/rucka/gilberto/commit/c2a808d5f1516a82784ddef2fb5840c6d253cc3f) Thanks [@rucka](https://github.com/rucka)! - Add `connector-github` to capture a GitHub issue or pull request in the vault inbox. Fetch skips unchanged items and saves a new snapshot when the description, title or state changes.

- [#286](https://github.com/rucka/gilberto/pull/286) [`5456391`](https://github.com/rucka/gilberto/commit/545639143c66c01230be1d4ccc43423b7de20534) Thanks [@rucka](https://github.com/rucka)! - Add the optional Telegram connector to capture each new text message from an authorized chat as a separate vault note.

- [#300](https://github.com/rucka/gilberto/pull/300) [`16aa1bf`](https://github.com/rucka/gilberto/commit/16aa1bf2a88fc299a89e998c7d066f258e687b8f) Thanks [@rucka](https://github.com/rucka)! - Keep a link to a public Reddit thread with `connector-social`. The reader asks the official Reddit API to confirm the thread and community. Fetch saves the link with space for your notes and keeps your edits. Reddit content is never stored.

- [#281](https://github.com/rucka/gilberto/pull/281) [`08a1124`](https://github.com/rucka/gilberto/commit/08a112439f35aa84a54ea156c8fbf31d5a966933) Thanks [@rucka](https://github.com/rucka)! - Add the optional CalDAV connector to preview a local day and refresh Journey events while preserving manual entries and other calendars.

- [#215](https://github.com/rucka/gilberto/pull/215) [`086da19`](https://github.com/rucka/gilberto/commit/086da192c5b7c04095da7acddae2d71c9e83aabb) Thanks [@rucka](https://github.com/rucka)! - Scopes: `mechanic-forge-scope` (register a `folder`/`tag` scope in `anatomy/scopes.md`), `mechanic-scope-move` (switch layout, moving files and rewriting path wikilinks, all-or-nothing), scope-aware path resolver `_lib/scopes`; `promote`/`collapse` accept `scopes/<scope>/…` paths.

- [#208](https://github.com/rucka/gilberto/pull/208) [`b1379e3`](https://github.com/rucka/gilberto/commit/b1379e324dae75fa83113e8f4311b17dc3c1d6ac) Thanks [@rucka](https://github.com/rucka)! - New skill `utility-translate`: translate content into a target language (`--to`, optional `--from`). `script.py` extracts protected spans (URLs, emails, `[[wikilinks]]`, `@mentions`, code) and verifies the agent's translation kept them verbatim (`PROTECTED_SPAN_LOST`); read-only, stdlib only.

- [#87](https://github.com/rucka/gilberto/pull/87) [`4b8ec1d`](https://github.com/rucka/gilberto/commit/4b8ec1d72dac7cc67d2da38d572f3f051ea4db3a) Thanks [@rucka](https://github.com/rucka)! - Sub-command placeholders `install`, `update`, `status`, `plugin {list,enable,disable,install,update,remove}` registered through `commandRegistry`; each prints `<cmd> not yet implemented — …` to stderr and exits 0. Registry metadata gains optional `subcommands`.

- [#92](https://github.com/rucka/gilberto/pull/92) [`2d5e73b`](https://github.com/rucka/gilberto/commit/2d5e73b2da949382242c197bcd921121ba811b0c) Thanks [@rucka](https://github.com/rucka)! - Wizard steps 7-8: `.claude/settings.json` hook merge + dispatchers, macOS launchd plists (written, not loaded; Linux stub). New flag `--launchd-in-ci`.

- [#85](https://github.com/rucka/gilberto/pull/85) [`0166989`](https://github.com/rucka/gilberto/commit/0166989a43c44315eceb580960e7c220d7856f82) Thanks [@rucka](https://github.com/rucka)! - Alpha npm publish on dist-tag `next`: `gilberto` + `@foomakers/gilberto-vault-bootstrap` versioned in lock-step (`0.x.y-next.N`), `latest` untouched.

- [#148](https://github.com/rucka/gilberto/pull/148) [`1a66600`](https://github.com/rucka/gilberto/commit/1a66600beb59d9a64327edc63c258bbf79a148b4) Thanks [@rucka](https://github.com/rucka)! - `gilberto plugin install <name|repo-url>` / `remove <name>`: bundled, single and multi-plugin repo sources; contributions staged and moved atomically into the vault; `--force`, `--dry-run`, `--purge`.

- [#160](https://github.com/rucka/gilberto/pull/160) [`1ab12e0`](https://github.com/rucka/gilberto/commit/1ab12e0a4a5569c771786b09cb6cb2d5248fffbb) Thanks [@rucka](https://github.com/rucka)! - `gilberto plugin list|enable|disable`: toggle a plugin's contributions and `Enabled` registry column (stash under `anatomy/.plugins/<name>/`, `--dry-run`, atomic with rollback). `install` merges `gilberto.preferences` into `anatomy/preferences.md` as marker blocks; `remove` cuts them. `install --force` on a disabled plugin is refused.

- [#159](https://github.com/rucka/gilberto/pull/159) [`e81ad10`](https://github.com/rucka/gilberto/commit/e81ad10ee0669c6f883bd3270f430f7af2d5c072) Thanks [@rucka](https://github.com/rucka)! - Playbooks are merged per event from `core.md` + one file per contributor (`_lib.playbook.resolve`). `mechanic-forge-playbook --mode=core` writes `<event>/core.md`; plugin manifest `gilberto.playbooks` keys are `<domain>/<event>` (breaking: no longer `<pillar>/<event>`); plugin name `core` is reserved.

- [#161](https://github.com/rucka/gilberto/pull/161) [`bfe584c`](https://github.com/rucka/gilberto/commit/bfe584c0c01d735cb3022b5ff3f325d6df0fd814) Thanks [@rucka](https://github.com/rucka)! - Universal-process routing: `gilberto.routes` (`next|surface|reflect` → declared skill, pillar only) validated at install, stored in the `anatomy/plugins.md` `Routes` column (legacy 3/4-column registries upgrade on first write); `_lib.plugins.routes(root, process)` resolves enabled routes.

- [#155](https://github.com/rucka/gilberto/pull/155) [`cd6ce96`](https://github.com/rucka/gilberto/commit/cd6ce96b9eab95ba838018b545b78943154b77bb) Thanks [@rucka](https://github.com/rucka)! - `gilberto-capability-intelligence-archive-source`: copy an entity's original into `_sources/` or record a reference, linked from the `original` frontmatter; `archive` ignores `original` on re-run.

- [#156](https://github.com/rucka/gilberto/pull/156) [`7851671`](https://github.com/rucka/gilberto/commit/785167185dc7cd8dd1249aee5b4b1ce9d91e8448) Thanks [@rucka](https://github.com/rucka)! - `gilberto-capability-intelligence-promote`: promote an entity to a folder entity via `mechanic-vault-promote` and refresh the index; `refresh-index` links promoted entities as `<e>/<e>`, `archive` treats a promoted entity as the existing note.

- [#158](https://github.com/rucka/gilberto/pull/158) [`7153a1d`](https://github.com/rucka/gilberto/commit/7153a1df223a977c88f65a8bd97c17753ca1c5ec) Thanks [@rucka](https://github.com/rucka)! - `gilberto-process-structure`: STRUCTURE step after ingest — runs the `structure/<pillar>-ingested` playbook (archive, archive-source, refresh-index once per run); ingest invokes it after archiving; fresh vaults seed the playbook, template `intelligence/note` and source `ingest`.

- [#164](https://github.com/rucka/gilberto/pull/164) [`b029192`](https://github.com/rucka/gilberto/commit/b0291923dcb10d8fd558e7e377c4bb6e0d08a21e) Thanks [@rucka](https://github.com/rucka)! - Add `gilberto-capability-journey-daily-link-day`: creates `journey/YYYY/MM/YYYY-MM-DD.md` from the seeded `anatomy/templates/journey/day/day.md` and links the entities touched that day in an additive managed block (idempotent, atomic).

- [#170](https://github.com/rucka/gilberto/pull/170) [`5fd26dd`](https://github.com/rucka/gilberto/commit/5fd26dd47ef4b7a374d18bbcf22d25421a7c2944) Thanks [@rucka](https://github.com/rucka)! - `/gilberto-process-surface morning-briefing`: the 07:00 job fills `## Briefing` in today's day note (managed block) with a narrative of the intelligence changes since yesterday, driven by the seeded `surface/morning-briefing` playbook (plugin contributors merge after core). Idempotent per day (`--force` rewrites); loads its launchd job on first run.

- [#173](https://github.com/rucka/gilberto/pull/173) [`c2d999c`](https://github.com/rucka/gilberto/commit/c2d999ca8fec06da0933d24f303f0924c0338afc) Thanks [@rucka](https://github.com/rucka)! - `/gilberto-process-surface` gains `weekly`, `pre-meeting --meeting=<subject>` and `on-demand --query=<text>`: each returns a narrative (windows 7/30/30 days, no vault write) driven by its seeded `surface/<archetype>` playbook. Enabled plugin `surface` routes run after the core steps in every archetype, `morning-briefing` included.

- [#165](https://github.com/rucka/gilberto/pull/165) [`766430e`](https://github.com/rucka/gilberto/commit/766430eca28119b828a0825979634aa444ff3ca8) Thanks [@rucka](https://github.com/rucka)! - `gilberto-capability-intelligence-distill`: scan the day's intelligence entities (summarize select), validate the agent's linked claims/contradictions/todos, append todos to `journey/tasks.md`; task append shared via `_lib/tasks`.

- [#166](https://github.com/rucka/gilberto/pull/166) [`5cea39e`](https://github.com/rucka/gilberto/commit/5cea39e71e0cd4136e4a36d08cae5d5a71a251c4) Thanks [@rucka](https://github.com/rucka)! - Add `gilberto-capability-intelligence-refresh-state`: managed state block in `intelligence/intelligence.md` (counts, last ingest, stale topics via `topic-stale-days`, default 30); seed `preferences.md` carries `topic-stale-days: 30`.

- [#167](https://github.com/rucka/gilberto/pull/167) [`c9f5e6e`](https://github.com/rucka/gilberto/commit/c9f5e6ea0e872402b949984d14e39927e5e7b57f) Thanks [@rucka](https://github.com/rucka)! - Add `gilberto-capability-anatomy-evolution-check`: proposes topics, sources and playbooks in the daily note `## Summary` with accept/reject markers and applies accepted ones via `mechanic-forge-*`. Seeds `evolve-min-pattern-frequency` and `evolve-lookback-days` thresholds.

- [#203](https://github.com/rucka/gilberto/pull/203) [`59c511e`](https://github.com/rucka/gilberto/commit/59c511e5cef3dbb36b23fd9f0748c8ce5cfe5544) Thanks [@rucka](https://github.com/rucka)! - New skill `utility-humanize`: `extract` protected spans (URLs, wikilinks, mentions, code, dates, numbers) + tone from `anatomy/preferences.md ## Tone`; the agent polishes; `verify` fails closed with `PROTECTED_SPAN_LOST`. Read-only.

- [#77](https://github.com/rucka/gilberto/pull/77) [`25f1a6b`](https://github.com/rucka/gilberto/commit/25f1a6b09639cea3f45d3e2b09741e36abaa38a6) Thanks [@rucka](https://github.com/rucka)! - Bootstrap `apps/cli` workspace: manifest, tsconfigs with path aliases, vitest config, placeholder entry points, postbuild chmod.

- [#83](https://github.com/rucka/gilberto/pull/83) [`5c57b69`](https://github.com/rucka/gilberto/commit/5c57b69981ed26e5b84d82f7ba1c63b522acc79b) Thanks [@rucka](https://github.com/rucka)! - Commander v11 entry point (`cli.ts`): `--version`, `--help`, global options (`--log-level`, `-v/--verbose`, `--no-banner`, `--json`), banner pre-action hook on stderr, `main()` with Commander-aware exit codes; placeholder logger.

- [#86](https://github.com/rucka/gilberto/pull/86) [`568e77a`](https://github.com/rucka/gilberto/commit/568e77a9ebee54d4cb7505104288a905ac7a4905) Thanks [@rucka](https://github.com/rucka)! - Command registry + typed dispatcher, per-command layout, `_hello` reference command ([#38](https://github.com/rucka/gilberto/issues/38))

- [#88](https://github.com/rucka/gilberto/pull/88) [`68c0984`](https://github.com/rucka/gilberto/commit/68c0984fb3ca462f8c1db099b146ad7037200ae0) Thanks [@rucka](https://github.com/rucka)! - Logger with level support (stderr-only, chalk colours), `GILBERTO_LOG_LEVEL` env resolution (flag > env > info), finalised error handling (single `Error:` line, stack only at debug, `unhandledRejection` fallback) and `diagnose()` placeholder.

- [#91](https://github.com/rucka/gilberto/pull/91) [`b1bda37`](https://github.com/rucka/gilberto/commit/b1bda37347a9233bd54e3f019ff436016ef098b3) Thanks [@rucka](https://github.com/rucka)! - Install wizard: refuse non-empty or non-directory targets up-front (exit 1); reject topic seed names with path separators, `.` or `..` (exit 64); render CLAUDE.md root verbatim for targets containing `$` patterns.

- [#91](https://github.com/rucka/gilberto/pull/91) [`b1bda37`](https://github.com/rucka/gilberto/commit/b1bda37347a9233bd54e3f019ff436016ef098b3) Thanks [@rucka](https://github.com/rucka)! - Wizard step 4: materialize the vault skeleton (5 pillars, `network/`, `anatomy/`, `_ingest/`, root `CLAUDE.md`, per-topic folder-notes) in `$TMPDIR/gilberto-install-<pid>/`, then atomic rename to the target; rollback on error/SIGINT (exit 130). `vault-bootstrap` exports `renderPillarNote`/`renderTopicNote`.

- [#89](https://github.com/rucka/gilberto/pull/89) [`6db5e6a`](https://github.com/rucka/gilberto/commit/6db5e6a9d9cab905922a35d86c63e0f41e6bc265) Thanks [@rucka](https://github.com/rucka)! - `gilberto install` wizard steps 5-6: bundled plugin listing (info only) and anatomy seed copy from `@foomakers/gilberto-vault-bootstrap` into the temp vault before commit (`{{DATE}}` substitution in `.md`, byte copy otherwise, topic rows, exit 70 on missing/unreadable seed, exit 130 on Ctrl+C).

- [#146](https://github.com/rucka/gilberto/pull/146) [`b60e20b`](https://github.com/rucka/gilberto/commit/b60e20bae09917a41e2ddd34a6654514ae3fd80d) Thanks [@rucka](https://github.com/rucka)! - Plugin manifest Zod schema + `validateManifest(dir)`; `gilberto-core` manifest lists all shipped skills under a `gilberto` block; documented in `plugins/MANIFEST.md`.

### Patch Changes

- [#149](https://github.com/rucka/gilberto/pull/149) [`c256b53`](https://github.com/rucka/gilberto/commit/c256b53dd70cca5f93bb0c2d562a8fd722ae8a76) Thanks [@rucka](https://github.com/rucka)! - Fix hooks to invoke marketplace-installed process skills without requiring vault-local skill files. Hooks remain non-blocking and scheduled jobs remain inactive until enabled.

- [#214](https://github.com/rucka/gilberto/pull/214) [`bff6ae7`](https://github.com/rucka/gilberto/commit/bff6ae78e4602e88b4698ddefe876d79a351f3b5) Thanks [@rucka](https://github.com/rucka)! - `utility-classify-medical`: urine-as-subject detected from headings/dipstick analytes/sample synonyms (not only `Campione:`); stale `.classification.json` removed on confident re-run; unwritable sidecar dir → `sidecar-unwritable` error instead of traceback.

- [#244](https://github.com/rucka/gilberto/pull/244) [`cbe56e6`](https://github.com/rucka/gilberto/commit/cbe56e698b7a3d33e76ee668a9e49f8fb0520ecf) Thanks [@rucka](https://github.com/rucka)! - CI `changeset` check: a PR needs a `.changeset/*.md` or the `no-changeset` label.

- [#245](https://github.com/rucka/gilberto/pull/245) [`0edf014`](https://github.com/rucka/gilberto/commit/0edf0144c9e62ff62285e7f781087e87dc6c82a6) Thanks [@rucka](https://github.com/rucka)! - `pnpm release <pre|rc|final> [--version X.Y.Z] [--dry-run]`: prints the release plan (same `plan()` as CI) and dispatches `version.yml`; refused plans exit 1 without dispatching. Root `RELEASE.md` and `DEVELOPMENT.md`.

- [#246](https://github.com/rucka/gilberto/pull/246) [`92be6f8`](https://github.com/rucka/gilberto/commit/92be6f8ad0c135ae3df3f702fedf8196e574918e) Thanks [@rucka](https://github.com/rucka)! - GitHub Release body from the Changesets `CHANGELOG.md` section (fallback: generated notes); `final` releases redeploy the website after publish (`WEBSITE_DEPLOY_ENABLED` gated).

- [#248](https://github.com/rucka/gilberto/pull/248) [`246b536`](https://github.com/rucka/gilberto/commit/246b536bb9171bf74ea1fc73aab48c10224e3e0c) Thanks [@rucka](https://github.com/rucka)! - Website: static export deployed to Cloudflare Pages (replaces Vercel): generated `_redirects`, build-time search index, e2e served from `out/`.

- [#90](https://github.com/rucka/gilberto/pull/90) [`2236369`](https://github.com/rucka/gilberto/commit/2236369b0d228fe9b64cb0e54560f5d2b27b315b) Thanks [@rucka](https://github.com/rucka)! - `gilberto install` wizard steps 1-3: target path, overwrite check, topic seeds (`--seed-topics`, `--non-interactive`, `--verbose` trace). No filesystem writes yet.

- [#97](https://github.com/rucka/gilberto/pull/97) [`b363d9a`](https://github.com/rucka/gilberto/commit/b363d9aebb6b0974c882e77ef4808473301c26ab) Thanks [@rucka](https://github.com/rucka)! - Release process aligned with pair: dispatch-only pre/rc/final channels (`X.Y.Z-pre.N` / `-rc.N` on npm `next`, finals on `latest`).

- [#93](https://github.com/rucka/gilberto/pull/93) [`77c9f2b`](https://github.com/rucka/gilberto/commit/77c9f2b860808f01a3564ba5c8b129d01fa22fa0) Thanks [@rucka](https://github.com/rucka)! - install: `step=skeleton` verbose event, 8-step help inventory; bootstrap smoke matrix (ubuntu/macOS × Node 22/24) + `pnpm cli:smoke`.

- Updated dependencies [[`a670f79`](https://github.com/rucka/gilberto/commit/a670f79065d793f4dd50a7c6f4836c649e8612db), [`0166989`](https://github.com/rucka/gilberto/commit/0166989a43c44315eceb580960e7c220d7856f82), [`b363d9a`](https://github.com/rucka/gilberto/commit/b363d9aebb6b0974c882e77ef4808473301c26ab), [`7153a1d`](https://github.com/rucka/gilberto/commit/7153a1df223a977c88f65a8bd97c17753ca1c5ec), [`b029192`](https://github.com/rucka/gilberto/commit/b0291923dcb10d8fd558e7e377c4bb6e0d08a21e), [`703db94`](https://github.com/rucka/gilberto/commit/703db94d47d4bc72f8a1ef991bd387ba1704085a), [`b1bda37`](https://github.com/rucka/gilberto/commit/b1bda37347a9233bd54e3f019ff436016ef098b3), [`a7c2402`](https://github.com/rucka/gilberto/commit/a7c2402f882619dd1e54efae7a490085b42f6d71), [`77704e2`](https://github.com/rucka/gilberto/commit/77704e23ee25437d416cc4cb03c7f23aab5ad271)]:
  - @foomakers/gilberto-vault-bootstrap@0.1.0
