#!/usr/bin/env bash
# Smoke for `gilberto install` (Path B). Usage: bootstrap.sh [base|launchd|path-a|windows|linux]
# Env: GILBERTO_BIN (default: gilberto), SMOKE_BUDGET_SECONDS (default 180).
set -u
here=$(cd "$(dirname "$0")" && pwd)
. "$here/assertions.sh"
BIN=${GILBERTO_BIN:-gilberto}
BUDGET=${SMOKE_BUDGET_SECONDS:-180}
mode=${1:-base}
work=$(mktemp -d "${RUNNER_TEMP:-${TMPDIR:-/tmp}}/gilberto-smoke.XXXXXX")
PLISTS=(com.foomakers.gilberto.morning-briefing com.foomakers.gilberto.reflect-day)
cleanup() {
  if [ "$mode" = launchd ]; then
    for l in "${PLISTS[@]}"; do rm -f "$HOME/Library/LaunchAgents/$l.plist"; done
  fi
  rm -rf "$work"
}
trap cleanup EXIT

if [ "$mode" = windows ]; then
  # #301: native Windows (Git Bash on windows-latest): spaces in path, inactive Task Scheduler defs, hooks skipped, Path A shim.
  command -v cygpath >/dev/null 2>&1 && work=$(cygpath -m "$work")
  export LOCALAPPDATA="$work/local"; mkdir -p "$LOCALAPPDATA"
  vault="$work/my vault"
  "$BIN" install "$vault" --launchd-in-ci --non-interactive --no-banner --verbose >"$work/out" 2>&1
  assert_exit 0 $? "windows install"
  out=$(cat "$work/out")
  assert_tree "$vault" me/me.md pulse/pulse.md anatomy/anatomy.md CLAUDE.md _ingest/.gitkeep
  assert_absent "$vault/.claude/hooks"
  assert_contains "$out" "hooks skipped on Windows" "hooks notice"
  case "$out" in *merged-keys=*) _fail "hooks reported installed on Windows" ;; esac
  for l in morning-briefing reflect-day ingest; do
    f="$LOCALAPPDATA/gilberto/tasks/com.foomakers.gilberto.$l.xml"
    assert_file "$f"
    node -e 'const x=require("fs").readFileSync(process.argv[1]).subarray(2).toString("utf16le");if(!x.includes("<Enabled>false</Enabled>")||!x.includes("my vault"))process.exit(1)' "$f" || _fail "task not inactive/quoted: $f"
  done
  PY=$(command -v python3 || command -v python)
  skill="$here/../../../../plugins/gilberto-core/skills/gilberto/script.py"
  "$PY" "$skill" --target-path="$work/skill vault" >"$work/out-a" 2>"$work/err-a"
  assert_exit 0 $? "windows path A skill"
  assert_contains "$(cat "$work/out-a")" "hooks: skipped" "skill summary"
  assert_file "$work/skill vault/me/me.md"
  finish; rc=$?; exit $rc
fi

if [ "$mode" = linux ]; then
  # #302: Linux install writes inactive systemd user units (verified by systemd-analyze) or cron fragments, never enables/edits crontab.
  [ "$(uname)" = Linux ] || { echo "linux mode requires Linux" >&2; exit 2; }
  unset XDG_CONFIG_HOME # runners preset it; units must land under the sandboxed HOME
  export HOME="$work/home"; mkdir -p "$HOME" "$work/bin"
  printf '#!/bin/sh\nexit 0\n' >"$work/bin/claude"
  printf '#!/bin/sh\necho "$@" >>"%s/calls"\nexit ${STUB_SYSTEMCTL:-0}\n' "$work" >"$work/bin/systemctl"
  printf '#!/bin/sh\necho "$@" >>"%s/calls"\nexit 1\n' "$work" >"$work/bin/crontab"
  chmod +x "$work/bin/"*
  export PATH="$work/bin:$PATH"
  vault="$work/my vault"
  "$BIN" install "$vault" --no-hooks --launchd-in-ci --non-interactive --no-banner >"$work/out" 2>&1
  assert_exit 0 $? "linux install (systemd)"
  units="$HOME/.config/systemd/user"
  for u in morning-briefing.timer morning-briefing.service reflect-day.timer reflect-day.service ingest.path ingest.service; do
    assert_file "$units/com.foomakers.gilberto.$u"
  done
  assert_absent "$HOME/.config/gilberto/scheduler"
  systemd-analyze --user verify "$units"/com.foomakers.gilberto.* >"$work/verify" 2>&1 || _fail "systemd-analyze verify: $(cat "$work/verify")"
  grep -qE 'enable|daemon-reload|^-l' "$work/calls" && _fail "install enabled/loaded a job: $(cat "$work/calls")"
  export HOME="$work/home-cron"; mkdir -p "$HOME"
  STUB_SYSTEMCTL=1 "$BIN" install "$work/cron vault" --no-hooks --launchd-in-ci --non-interactive --no-banner >"$work/out-cron" 2>&1
  assert_exit 0 $? "linux install (cron)"
  assert_contains "$(cat "$work/out-cron")" "cron fragments written" "cron stdout"
  for l in morning-briefing reflect-day ingest; do assert_file "$HOME/.config/gilberto/scheduler/com.foomakers.gilberto.$l.cron"; done
  assert_absent "$HOME/.config/systemd"
  finish; rc=$?; exit $rc
fi

pillars=(me pulse projects intelligence journey)
core=(me/me.md pulse/pulse.md projects/projects.md intelligence/intelligence.md journey/journey.md
  network/network.md network/people network/companies _ingest/.gitkeep .claude/skills CLAUDE.md
  anatomy intelligence/ai/ai.md intelligence/product/product.md
  anatomy/anatomy.md anatomy/gilberto.md anatomy/topics.md anatomy/plugins.md anatomy/preferences.md
  anatomy/playbooks anatomy/playbooks/reflect/day/core.md anatomy/playbooks/reflect/day/external-sources.md anatomy/playbooks/surface/pre-meeting/core.md anatomy/playbooks/surface/weekly/core.md anatomy/playbooks/surface/on-demand/core.md anatomy/templates/journey/day/day.md)
steps=(path overwrite topics plugins skeleton anatomy hooks launchd)

if [ "$mode" = launchd ]; then
  [ "$(uname)" = Darwin ] || { echo "launchd mode requires macOS" >&2; exit 2; }
  export HOME="$work/home"; mkdir -p "$HOME"
  vault="$work/vault"
  "$BIN" install "$vault" --no-hooks --launchd-in-ci --non-interactive --no-banner >"$work/out" 2>&1
  assert_exit 0 $? "install --launchd-in-ci"
  for l in "${PLISTS[@]}"; do
    p="$HOME/Library/LaunchAgents/$l.plist"
    assert_file "$p"
    plutil -lint "$p" >/dev/null 2>&1 || _fail "plutil -lint failed: $p"
  done
  finish; rc=$?; exit $rc
fi

if [ "$mode" = path-a ]; then
  # #48 AC-9: Path A (skill script) and Path B (direct CLI) yield the same tree; AC-6 summary from real CLI.
  skill="$here/../../../../plugins/gilberto-core/skills/gilberto/script.py"
  export HOME="$work/home-b"; mkdir -p "$HOME"
  "$BIN" install "$work/b" --no-launchd --non-interactive --no-banner --seed-topics='intelligence=ai,product' >"$work/out-b" 2>&1
  assert_exit 0 $? "path B install"
  export HOME="$work/home-a"; mkdir -p "$HOME"
  PATH="$(dirname "$(command -v "$BIN")"):$PATH" python3 "$skill" --target-path="$work/a" \
    --seed-topics='intelligence=ai,product' --disable-launchd >"$work/out-a" 2>"$work/err-a"
  assert_exit 0 $? "path A skill"
  sum=$(cat "$work/out-a")
  for w in "vault: $work/a" "pillars: 6" "hooks: merged" "launchd: skipped"; do assert_contains "$sum" "$w" "skill summary"; done
  grep -qE '^anatomy seeds: [1-9]' "$work/out-a" || _fail "skill summary: no anatomy seeds: $sum"
  diff <(cd "$work/b" && find . -type f | sort) <(cd "$work/a" && find . -type f | sort) || _fail "Path A tree != Path B tree"
  diff <(cd "$work/home-b" && find . -type f | sort) <(cd "$work/home-a" && find . -type f | sort) || _fail "Path A HOME != Path B HOME"
  finish; rc=$?; exit $rc
fi

vault="$work/test-vault"
real_home=$HOME
export HOME="$work/home"; mkdir -p "$HOME"

# AC-1/3/8/9: full install, verbose, timed
start=$SECONDS
"$BIN" install "$vault" --no-launchd --no-hooks --non-interactive --verbose --no-banner \
  --seed-topics 'intelligence=ai,product' >"$work/out" 2>"$work/err"
rc=$?
dur=$((SECONDS - start))
out=$(cat "$work/out" "$work/err")
echo "metric: install_duration_seconds=$dur"
assert_exit 0 $rc "install"
[ "$dur" -lt "$BUDGET" ] || _fail "install took ${dur}s, budget ${BUDGET}s"
assert_tree "$vault" "${core[@]}"
for s in "${steps[@]}"; do assert_contains "$out" "step=$s" "verbose output"; done
# AC-8: logger writes everything to stderr with no level prefix; under --verbose the happy path
# emits only `step=` / `wrote ` trace lines, so any other stderr line is an error/warn event.
bad=$(grep -vE '^(step=[a-z]+ |wrote (file|dir)=)' "$work/err")
[ -z "$bad" ] || _fail "unexpected stderr on happy path: $bad"
assert_absent "$HOME/Library"

# AC-6: re-run on existing vault => exit 2
"$BIN" install "$vault" --no-launchd --no-hooks --non-interactive --no-banner >"$work/out2" 2>&1
assert_exit 2 $? "second install"
assert_contains "$(cat "$work/out2")" "gilberto update" "second install upgrade hint"

# AC-7: help lists flags and 8-step inventory
help=$("$BIN" install --help --no-banner 2>&1)
for f in --seed-topics --no-hooks --no-launchd --launchd-in-ci --non-interactive --verbose; do
  assert_contains "$help" "$f" "help"
done
for n in "1 target path" "2 overwrite" "3 topic" "4 vault skeleton" "5 plugins" "6 anatomy" "7 .claude hooks" "8 launchd"; do
  assert_contains "$help" "$n" "help"
done

HOME=$real_home
finish; rc=$?; exit $rc
