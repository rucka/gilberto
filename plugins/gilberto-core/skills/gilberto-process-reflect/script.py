#!/usr/bin/env python3
"""gilberto-process-reflect: filesystem + dispatch side of REFLECT day (the LLM only writes the narrative in SKILL.md)."""
import datetime
import fcntl
import glob
import hashlib
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from _lib import atomic_write, frontmatter, playbook, reflect_external, result, vault_io  # noqa: E402
from _lib.result import MechanicError  # noqa: E402

LOCK = "journey/.reflect-day.lock"
LINK_DAY, EVOLVE = "gilberto-capability-journey-daily-link-day", "gilberto-capability-anatomy-evolution-check"
OPEN, CLOSE = "<!-- gilberto:day-summary -->", "<!-- /gilberto:day-summary -->"
LINKS_OPEN, LINKS_CLOSE = "<!-- gilberto:day-links -->", "<!-- /gilberto:day-links -->"
STATE = re.compile(r"^<!-- gilberto:day-summary-state ([0-9a-f]{64}) -->\r?$", re.M)
WIKILINK = re.compile(r"\[\[([^\]|]+)(?:\|[^\]]*)?\]\]")
SUMMARY = re.compile(r"^## Summary[ \t]*\r?$", re.M)
JOURNAL = re.compile(r"^## Journal[ \t]*\r?$", re.M)
HEADING = re.compile(r"^## ", re.M)
EMPTY = "_no activity_"


def _parse(argv):
    p = result.ArgParser(prog="gilberto-process-reflect")
    p.add_argument("cadence", choices=("day",))
    p.add_argument("step", choices=("prepare", "write", "collect-external"))
    p.add_argument("--date")
    p.add_argument("--source")
    p.add_argument("--narrative-file")
    p.add_argument("--external-analysis-file")
    return p.parse_args(argv)


def _date(a, env):
    if a.date is None:
        return (datetime.datetime.fromisoformat(env["GILBERTO_NOW"]) if env.get("GILBERTO_NOW") else datetime.datetime.now()).strftime("%Y-%m-%d")
    try:
        return datetime.date.fromisoformat(a.date).isoformat()
    except ValueError:
        raise MechanicError("INVALID_ARGS", detail=f"invalid --date {a.date!r}")


def _steps(root):
    pb = playbook.resolve(root, "reflect", "day")
    if pb is None:
        raise MechanicError("NO_PLAYBOOK", event="day")
    steps = pb["dispatch_to"]
    bad = [s for s in steps if not re.fullmatch(r"gilberto-[a-z0-9][a-z0-9-]*", s)]
    if bad or not steps:
        raise MechanicError("INVALID_PLAYBOOK", event="day", detail="dispatch_to must list gilberto-* skills (got %s)" % (", ".join(bad) or "none"))
    return steps


def _find_skill(env, name):
    base = env.get("GILBERTO_SKILLS_DIR") or os.path.join(env.get("HOME", os.path.expanduser("~")), ".claude", "plugins")
    hits = sorted(glob.glob(os.path.join(glob.escape(base), "**", "skills", name, "script.py"), recursive=True))
    return hits[0] if hits else None


def _run_step(script, date, env):
    try:
        r = subprocess.run([sys.executable, script, f"--date={date}"], capture_output=True, text=True, env={**os.environ, **env}, timeout=120)
        out = json.loads(r.stdout.strip().splitlines()[-1])
    except (subprocess.TimeoutExpired, ValueError, IndexError):
        return None, "WRITE_FAILED"
    if r.returncode != 0 or not isinstance(out, dict) or out.get("status") == "error":
        errs = out.get("errors") if isinstance(out, dict) else None
        return None, (errs[0].get("code") if errs and isinstance(errs[0], dict) else None) or "STEP_FAILED"
    return out, None


def _read(root, rel):
    try:
        with open(vault_io.resolve(root, rel), "rb") as f:
            return f.read().decode("utf-8")
    except FileNotFoundError:
        return None
    except UnicodeDecodeError:
        raise MechanicError("INVALID_ENCODING", input=rel)


def _span(text, open_m, close_m, name):
    """-> (start, end) of the managed block or None; unpaired/duplicate/misordered markers -> INVALID_INDEX."""
    no, nc = text.count(open_m), text.count(close_m)
    if no != nc or no > 1 or (no and text.index(open_m) > text.index(close_m)):
        raise MechanicError("INVALID_INDEX", block=name)
    return (text.index(open_m), text.index(close_m) + len(close_m)) if no else None


def _section(text, heading):
    m = heading.search(text)
    if not m:
        return ""
    nxt = HEADING.search(text, m.end())
    return text[m.end():nxt.start() if nxt else len(text)]


def _fingerprint(root, entities, journal):
    h = hashlib.sha256()
    for p in entities:
        try:
            with open(vault_io.resolve(root, p + ".md"), "rb") as f:
                data = f.read()
        except (OSError, MechanicError):
            data = b"\0missing"
        h.update(p.encode() + b"\0" + data + b"\0")
    h.update(journal.encode())
    return h.hexdigest()


def _insert(text, block, eol):
    m = SUMMARY.search(text)
    if not m:
        return text + ("" if text.endswith("\n") else eol) + f"{eol}## Summary{eol}{eol}{block}{eol}"
    start = m.end() + 1
    if m.end() == len(text):
        text += eol
        start = len(text)
    nxt = HEADING.search(text, start)
    p = start + len(text[start:nxt.start() if nxt else len(text)].rstrip("\r\n"))
    sep = eol * 2 if p > start else eol
    return text[:p] + sep + block + ("" if text[p:p + 1] in ("\r", "\n") and p > start else eol) + text[p:]


def _state(root, date, env, steps):
    """Shared by prepare/write: ensure the day note, return the facts the narrative is built on."""
    rel = f"journey/{date[:4]}/{date[5:7]}/{date}.md"
    skipped = []
    text = _read(root, rel)
    if text is not None:
        _span(text, OPEN, CLOSE, "day-summary")
    written = []
    if LINK_DAY in steps:
        script = _find_skill(env, LINK_DAY)
        if script is None:
            skipped.append(f"{LINK_DAY}: STEP_MISSING")
        else:
            out, err = _run_step(script, date, env)
            if err:
                raise MechanicError(err, step=LINK_DAY)
            written += [w for w in out.get("written", []) if isinstance(w, str)]
            text = _read(root, rel)
    if text is None:
        raise MechanicError("NOT_FOUND", input=rel)
    span = _span(text, OPEN, CLOSE, "day-summary")
    links = _span(text, LINKS_OPEN, LINKS_CLOSE, "day-links")
    entities = sorted({m.group(1) for m in WIKILINK.finditer(text[links[0]:links[1]])}) if links else []
    journal = _section(text, JOURNAL).strip().replace("\r\n", "\n")
    stored = STATE.search(text[span[0]:span[1]]) if span else None
    fp = _fingerprint(root, entities, journal)
    return {"rel": rel, "text": text, "span": span, "entities": entities, "journal": journal, "fp": fp, "unchanged": bool(stored and stored.group(1) == fp), "skipped": skipped, "written": written}


def _locked(root, fn):
    jdir = vault_io.resolve(root, "journey")
    if not os.path.isdir(jdir):
        raise MechanicError("NOT_FOUND", input="journey")
    lock = open(vault_io.resolve(root, LOCK), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock.close()
        return [], ["skipped (locked)"]
    try:
        return fn()
    finally:
        lock.close()


def _prepare(date, root, env, steps, sources):
    s = _state(root, date, env, steps)
    agent = [{"step": x, "installed": _find_skill(env, x) is not None} for x in steps if x not in (LINK_DAY, EVOLVE)]
    skipped = s["skipped"] + [f"{a['step']}: STEP_MISSING" for a in agent if not a["installed"]] + (["skipped (idempotent)"] if s["unchanged"] else [])
    extra = {"date": date, "note": s["rel"], "entities": s["entities"], "journal": s["journal"], "agentSteps": agent, "unchanged": s["unchanged"]}
    if sources:
        external = reflect_external.prepare(root, date, env, sources, s["text"], _span)
        extra.update(externalSources=external, localUnchanged=s["unchanged"])
        skipped += [f"{e['id']}: {e['status']}" for e in external if e["status"] not in ("ready", "unchanged")]
        if any(e["status"] == "ready" for e in external):
            extra["unchanged"] = False
            skipped = [x for x in skipped if x != "skipped (idempotent)"]
    return s["written"], skipped, extra


def _narrative(path, entities):
    text = ""
    if path:
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read().strip()
        except (OSError, UnicodeDecodeError):
            raise MechanicError("NOT_FOUND", input=path)
    if not text:
        if entities:
            raise MechanicError("INVALID_NARRATIVE", detail="narrative required: day has entities", missing=entities)
        return EMPTY
    if "<!-- gilberto:day-summary" in text or "<!-- /gilberto:day-summary" in text:
        raise MechanicError("INVALID_NARRATIVE", detail="narrative must not contain day-summary markers")
    missing = [p for p in entities if not re.search(r"\[\[" + re.escape(p) + r"(\||\]\])", text)]
    if missing:
        raise MechanicError("INVALID_NARRATIVE", detail="every entity must be cited as a [[wikilink]]", missing=missing)
    return text


def _write(a, date, root, env, steps, sources):
    output = reflect_external.load_analysis(a.external_analysis_file, sources)
    s = _state(root, date, env, steps)
    written, skipped = list(s["written"]), list(s["skipped"])
    text = new = s["text"]
    eol = "\r\n" if "\r\n" in text else "\n"
    external = reflect_external.prepare(root, date, env, sources, text, _span)
    if s["unchanged"]:
        skipped.append("skipped (idempotent)")
    else:
        body = _narrative(a.narrative_file, s["entities"])
        if sources and re.search(r"<!-- /?gilberto:external-reflection", body):
            raise MechanicError("INVALID_NARRATIVE", detail="external reflection markers are managed")
        block = f"{OPEN}\n{body}\n<!-- gilberto:day-summary-state {s['fp']} -->\n{CLOSE}".replace("\n", eol)
        new = text[:s["span"][0]] + block + text[s["span"][1]:] if s["span"] else _insert(text, block, eol)
    for entry in external:
        key, status = entry["id"], entry["status"]
        if status != "ready":
            if status != "unchanged":
                skipped.append(f"{key}: {status}")
            continue
        block, error = reflect_external.render(entry, output.get(key))
        if error:
            skipped.append(f"{key}: {error}")
            continue
        start, end = reflect_external.markers(key)
        bounds = _span(new, start, end, f"external-reflection {key}")
        block = block.replace("\n", eol)
        new = new[:bounds[0]] + block + new[bounds[1]:] if bounds else _insert(new, block, eol)
    if new != text:
        skipped = [x for x in skipped if x != "skipped (idempotent)"]
        new = frontmatter.set_key(new, "updated", date)
        try:
            atomic_write.atomic_write(vault_io.resolve(root, s["rel"]), new)
        except OSError:
            raise MechanicError("WRITE_FAILED")
        written.append(s["rel"])
    if EVOLVE in steps:
        script = _find_skill(env, EVOLVE)
        if script is None:
            skipped.append(f"{EVOLVE}: STEP_MISSING")
        else:
            out, err = _run_step(script, date, env)
            if err:
                result.log(f"evolution-check failed: {err}")
                skipped.append(f"{EVOLVE}: {err}")
            else:
                written += [w for w in out.get("written", []) if isinstance(w, str) and w not in written]
                skipped += [f"{EVOLVE}: {w}" for w in out.get("skipped", [])]
    return written, skipped


def main(argv=None, env=None):
    argv = sys.argv[1:] if argv is None else argv
    env = os.environ if env is None else env

    def go(argv, env):
        a = _parse(argv)
        root = vault_io.vault_root(env)
        date = _date(a, env)
        sources = reflect_external.load_config(root)
        if a.step == "collect-external":
            source = next((s for s in sources if s["id"] == a.source and s["adapter"] == "fetch-source"), None)
            if source is None or a.date is None or a.narrative_file or a.external_analysis_file:
                raise MechanicError("INVALID_ARGS", detail="collect-external requires --date and --source with one fetch-source ID")
            return _locked(root, lambda: reflect_external.collect(root, date, env, source))
        if a.source is not None:
            raise MechanicError("INVALID_ARGS", detail="--source is only for collect-external")
        steps = _steps(root)
        if a.step == "prepare":
            return _locked(root, lambda: _prepare(date, root, env, steps, sources))
        return _locked(root, lambda: _write(a, date, root, env, steps, sources))

    return result.run(go, argv, env)


if __name__ == "__main__":
    sys.exit(main())
