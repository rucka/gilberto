# @foomakers/gilberto-vault-bootstrap

## 0.1.0-pre.11

### Minor Changes

- [#85](https://github.com/rucka/gilberto/pull/85) [`0166989`](https://github.com/rucka/gilberto/commit/0166989a43c44315eceb580960e7c220d7856f82) Thanks [@rucka](https://github.com/rucka)! - Alpha npm publish on dist-tag `next`: `gilberto` + `@foomakers/gilberto-vault-bootstrap` versioned in lock-step (`0.x.y-next.N`), `latest` untouched.

- [#158](https://github.com/rucka/gilberto/pull/158) [`7153a1d`](https://github.com/rucka/gilberto/commit/7153a1df223a977c88f65a8bd97c17753ca1c5ec) Thanks [@rucka](https://github.com/rucka)! - `gilberto-process-structure`: STRUCTURE step after ingest — runs the `structure/<pillar>-ingested` playbook (archive, archive-source, refresh-index once per run); ingest invokes it after archiving; fresh vaults seed the playbook, template `intelligence/note` and source `ingest`.

- [#164](https://github.com/rucka/gilberto/pull/164) [`b029192`](https://github.com/rucka/gilberto/commit/b0291923dcb10d8fd558e7e377c4bb6e0d08a21e) Thanks [@rucka](https://github.com/rucka)! - Add `gilberto-capability-journey-daily-link-day`: creates `journey/YYYY/MM/YYYY-MM-DD.md` from the seeded `anatomy/templates/journey/day/day.md` and links the entities touched that day in an additive managed block (idempotent, atomic).

- [#168](https://github.com/rucka/gilberto/pull/168) [`703db94`](https://github.com/rucka/gilberto/commit/703db94d47d4bc72f8a1ef991bd387ba1704085a) Thanks [@rucka](https://github.com/rucka)! - Seed `anatomy/preferences.md > ## Cadences` with `morning-briefing: 07:00` and `reflect-day: 22:00`; add skill-side `_lib/cadences.py` (`daily()` reader, `apply()` plist `StartCalendarInterval` rewrite + guarded launchctl reload). Surface/reflect `activate.py` call `apply()`: `preferences.md` cadence overrides the plist time on activation (`rescheduled`, reload deferred when run by the job itself).

- [#306](https://github.com/rucka/gilberto/pull/306) [`b2f8c5f`](https://github.com/rucka/gilberto/commit/b2f8c5f7fa90b9124b8fe1153601d8b01b6d29dd) Thanks [@rucka](https://github.com/rucka)! - Breaking rename: the Path A skill `gilberto-process-vault-bootstrap` is now `/gilberto`, a single conversational entry (setup, supported CLI commands, vault skills, cited answers). No alias: update any saved prompts or docs that used the old name.

- [#91](https://github.com/rucka/gilberto/pull/91) [`b1bda37`](https://github.com/rucka/gilberto/commit/b1bda37347a9233bd54e3f019ff436016ef098b3) Thanks [@rucka](https://github.com/rucka)! - Wizard step 4: materialize the vault skeleton (5 pillars, `network/`, `anatomy/`, `_ingest/`, root `CLAUDE.md`, per-topic folder-notes) in `$TMPDIR/gilberto-install-<pid>/`, then atomic rename to the target; rollback on error/SIGINT (exit 130). `vault-bootstrap` exports `renderPillarNote`/`renderTopicNote`.

### Patch Changes

- [#79](https://github.com/rucka/gilberto/pull/79) [`a670f79`](https://github.com/rucka/gilberto/commit/a670f79065d793f4dd50a7c6f4836c649e8612db) Thanks [@rucka](https://github.com/rucka)! - Add `@foomakers/gilberto-vault-bootstrap`: seed content (anatomy, skeleton, hooks, launchd) + `getSeedRoot()`, `PILLARS`, `resolvePillarPath()`.

- [#97](https://github.com/rucka/gilberto/pull/97) [`b363d9a`](https://github.com/rucka/gilberto/commit/b363d9aebb6b0974c882e77ef4808473301c26ab) Thanks [@rucka](https://github.com/rucka)! - Release process aligned with pair: dispatch-only pre/rc/final channels (`X.Y.Z-pre.N` / `-rc.N` on npm `next`, finals on `latest`).

- [#129](https://github.com/rucka/gilberto/pull/129) [`a7c2402`](https://github.com/rucka/gilberto/commit/a7c2402f882619dd1e54efae7a490085b42f6d71) Thanks [@rucka](https://github.com/rucka)! - ingest launchd seed dispatches `gilberto-process-ingest`; new `gilberto-process-ingest` skill (classify `_ingest/` → pillar archive, idempotent job activation)

- [#142](https://github.com/rucka/gilberto/pull/142) [`77704e2`](https://github.com/rucka/gilberto/commit/77704e23ee25437d416cc4cb03c7f23aab5ad271) Thanks [@rucka](https://github.com/rucka)! - Seed `anatomy/preferences.md` documents `ingest-confidence` (ingest sidecar threshold).
