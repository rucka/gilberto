#!/usr/bin/env python3
"""gilberto-process-capture: filesystem side of the PreCompact capture (the LLM only distils observations in SKILL.md)."""
import datetime
import fcntl
import glob
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from _lib import atomic_write, frontmatter, result, vault_io  # noqa: E402
from _lib.result import MechanicError  # noqa: E402

CURSOR, LOCK = "journey/.capture.json", "journey/.capture.lock"
LINK_DAY = "gilberto-capability-journey-daily-link-day"
CAP = 100_000
JOURNAL = re.compile(r"^## Journal[ \t]*$", re.M)
HEADING = re.compile(r"^## ", re.M)


def _parse(argv):
    p = result.ArgParser(prog="gilberto-process-capture")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("read")
    r.add_argument("transcript", nargs="?")
    w = sub.add_parser("write")
    w.add_argument("--transcript", required=True)
    w.add_argument("--to", required=True, type=int)
    w.add_argument("--observations-file")
    return p.parse_args(argv)


def _lines(path):
    if not os.path.isfile(path):
        raise MechanicError("NOT_FOUND", input=path)
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().splitlines()
    except OSError:
        raise MechanicError("NOT_FOUND", input=path)


def _entries(lines):
    """-> [(line index, parsed dict | None)]; unparseable lines are logged and skipped."""
    out = []
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            e = json.loads(line)
        except ValueError:
            result.log(f"skipped unparseable transcript line {i + 1}")
            continue
        if isinstance(e, dict):
            out.append((i, e))
    return out


def _session(path, entries):
    for _, e in entries:
        if isinstance(e.get("sessionId"), str) and e["sessionId"]:
            return re.sub(r"[^A-Za-z0-9._-]", "_", e["sessionId"])
    return re.sub(r"[^A-Za-z0-9._-]", "_", os.path.splitext(os.path.basename(path))[0])


def _text(e):
    msg = e.get("message")
    role = e.get("type")
    if role not in ("user", "assistant") or not isinstance(msg, dict):
        return None, None
    c = msg.get("content")
    if isinstance(c, list):
        c = "\n".join(b["text"] for b in c if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str))
    return (role, c.strip()) if isinstance(c, str) and c.strip() else (None, None)


def _cursor(root):
    try:
        with open(os.path.join(root, CURSOR), encoding="utf-8") as f:
            c = json.load(f)
        return c if isinstance(c, dict) else {}
    except (OSError, ValueError):
        return {}


def _read(a, root):
    if not a.transcript:
        return [], ["no transcript"], {}
    lines = _lines(a.transcript)
    entries = _entries(lines)
    session, total = _session(a.transcript, entries), len(lines)
    cur = _cursor(root).get(session, 0)
    cur = cur if isinstance(cur, int) and 0 <= cur <= total else 0
    if cur == total:
        return [], ["idempotent"], {}
    text = "\n".join(f"{r}: {t}" for r, t in (_text(e) for i, e in entries if i >= cur) if r)
    truncated = len(text) > CAP
    return [], [], {"session": session, "text": text[-CAP:] if truncated else text, "to": total, "truncated": truncated}


def _find_skill(env, name):
    base = env.get("GILBERTO_SKILLS_DIR") or os.path.join(env.get("HOME", os.path.expanduser("~")), ".claude", "plugins")
    hits = sorted(glob.glob(os.path.join(base, "**", "skills", name, "script.py"), recursive=True))
    return hits[0] if hits else None


def _link_day(env, date):
    script = _find_skill(env, LINK_DAY)
    if script is None:
        raise MechanicError("STEP_MISSING", step=LINK_DAY)
    try:
        r = subprocess.run([sys.executable, script, f"--date={date}"], capture_output=True, text=True, env={**os.environ, **env}, timeout=120)
        out = json.loads(r.stdout)
    except (subprocess.TimeoutExpired, ValueError):
        raise MechanicError("WRITE_FAILED", step=LINK_DAY)
    if r.returncode != 0 or out.get("status") not in ("ok", "skipped"):
        errs = out.get("errors") or [{}]
        raise MechanicError(errs[0].get("code", "WRITE_FAILED"), step=LINK_DAY)


def _bullets(path):
    if not path:
        return []
    try:
        with open(path, encoding="utf-8") as f:
            raw = f.read().splitlines()
    except (OSError, UnicodeDecodeError):
        raise MechanicError("NOT_FOUND", input=path)
    return [l if l.startswith("- ") else f"- {l}" for l in (x.strip() for x in raw) if l]


def _merge(text, session, hhmm, bullets):
    open_m, close_m = f"<!-- gilberto:capture:{session} -->", f"<!-- /gilberto:capture:{session} -->"
    entry = f"### {hhmm}\n" + "\n".join(bullets)
    no, nc = text.count(open_m), text.count(close_m)
    if no != nc or no > 1 or (no and text.index(open_m) > text.index(close_m)):
        raise MechanicError("INVALID_INDEX", session=session)
    if no:
        c = text.index(close_m)
        return text[:c] + ("" if text[:c].endswith("\n") else "\n") + f"\n{entry}\n" + text[c:]
    block = f"{open_m}\n{entry}\n{close_m}"
    m = JOURNAL.search(text)
    if not m:
        return text + ("" if text.endswith("\n") else "\n") + f"\n## Journal\n\n{block}\n"
    start = m.end() + (1 if text[m.end():m.end() + 1] == "\n" else 0)
    nxt = HEADING.search(text, start)
    end = nxt.start() if nxt else len(text)
    p = start + len(text[start:end].rstrip())
    p += 1 if text[p:p + 1] == "\n" else 0
    lead = "" if p == 0 or text[p - 1] == "\n" else "\n"
    return text[:p] + f"{lead}\n{block}\n" + text[p:]


def _write(a, root, env):
    lines = _lines(a.transcript)
    session = _session(a.transcript, _entries(lines))
    bullets = _bullets(a.observations_file)
    jdir = vault_io.resolve(root, "journey")
    if not os.path.isdir(jdir):
        raise MechanicError("NOT_FOUND", input="journey")
    lock = open(vault_io.resolve(root, LOCK), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock.close()
        return [], ["locked"]
    try:
        now = datetime.datetime.fromisoformat(env["GILBERTO_NOW"]) if env.get("GILBERTO_NOW") else datetime.datetime.now()
        cursor = {**_cursor(root), session: a.to}
        cpath = vault_io.resolve(root, CURSOR)
        written = [CURSOR]
        note = note_rel = new = old = None
        if bullets:
            date = now.strftime("%Y-%m-%d")
            _link_day(env, date)
            note_rel = f"journey/{now:%Y}/{now:%m}/{date}.md"
            note = vault_io.resolve(root, note_rel)
            try:
                with open(note, "rb") as f:
                    old = f.read()
                text = old.decode("utf-8")
            except FileNotFoundError:
                raise MechanicError("NOT_FOUND", input=note_rel)
            except UnicodeDecodeError:
                raise MechanicError("INVALID_ENCODING", input=note_rel)
            new = frontmatter.set_key(_merge(text, session, now.strftime("%H:%M"), bullets), "updated", date)
            written = [note_rel, CURSOR]
        try:
            with atomic_write.Transaction() as tx:
                if note:
                    tx.write(note, new)
                try:
                    tx.write(cpath, json.dumps(cursor))
                except BaseException:
                    if note:
                        atomic_write.atomic_write(note, old.decode("utf-8"))
                    raise
        except OSError:
            raise MechanicError("WRITE_FAILED")
        return written, []
    finally:
        lock.close()


def main(argv=None, env=None):
    argv = sys.argv[1:] if argv is None else argv
    env = os.environ if env is None else env

    def go(argv, env):
        a = _parse(argv)
        root = vault_io.vault_root(env)
        return _read(a, root) if a.cmd == "read" else _write(a, root, env)

    return result.run(go, argv, env)


if __name__ == "__main__":
    sys.exit(main())
