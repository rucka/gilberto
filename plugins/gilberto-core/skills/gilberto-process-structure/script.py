#!/usr/bin/env python3
"""gilberto-process-structure: filesystem + dispatch side of STRUCTURE (the LLM picks topic/source/entity in SKILL.md)."""
import fcntl
import glob
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from _lib import atomic_write, frontmatter, result, validate, vault_io  # noqa: E402
from _lib.result import MechanicError  # noqa: E402

PILLARS = ("me", "pulse", "projects", "intelligence", "journey")
SIDECARS = (".ingest.json", ".error.md", ".structure.json")
INGEST, ERROR, CHOSEN = ".ingest.json", ".error.md", ".structure.json"
LOCK, RUN, REFRESH = ".structure.lock", ".structure.run", ".structure.refresh"
DEFAULT_SOURCE, DEFAULT_TEMPLATE = "ingest", "note"
OPS = ("archive", "archive-source", "refresh-index")


def _parse(argv):
    p = result.ArgParser(prog="gilberto-process-structure")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("scan")
    sub.add_parser("finish")
    a = sub.add_parser("apply")
    a.add_argument("--file", required=True)
    for k in ("topic", "source", "entity", "template"):
        a.add_argument(f"--{k}")
    return p.parse_args(argv)


def _lock(ingest):
    f = open(os.path.join(ingest, LOCK), "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def _owner(path):
    try:
        with open(path) as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return None


def _claim_run(ingest):
    path, me = os.path.join(ingest, RUN), os.getppid()
    owner = _owner(path)
    if owner is not None and owner != me and _alive(owner):
        return False
    with open(path, "w") as f:
        f.write(str(me))
    return True


def _release_run(ingest):
    path = os.path.join(ingest, RUN)
    if _owner(path) == os.getppid():
        os.unlink(path)


def _find_skill(env, name):
    base = env.get("GILBERTO_SKILLS_DIR") or os.path.join(env.get("HOME", os.path.expanduser("~")), ".claude", "plugins")
    hits = sorted(glob.glob(os.path.join(base, "**", "skills", name, "script.py"), recursive=True))
    return hits[0] if hits else None


def _op(pillar, step):
    return step[len(f"gilberto-capability-{pillar}-"):]


def _playbook_files(root, pillar):
    base = os.path.join(root, "anatomy", "playbooks", "structure")
    event = f"{pillar}-ingested"
    files = [os.path.join(base, f"{event}.md")]
    d = os.path.join(base, event)
    core = os.path.join(d, "core.md")
    files.append(core)
    if os.path.isdir(d):
        files += [os.path.join(d, n) for n in sorted(os.listdir(d)) if n.endswith(".md") and not n.startswith(".") and n != "core.md"]
    return [f for f in files if os.path.isfile(f)]


def _playbook(root, pillar):
    """Resolved dispatch_to (core first, contributors by filename, duplicates dropped); None = no playbook."""
    files = _playbook_files(root, pillar)
    if not files:
        return None
    steps = []
    for f in files:
        try:
            with open(f, encoding="utf-8") as fh:
                fm, _ = frontmatter.parse(fh.read())
        except (OSError, UnicodeDecodeError) as e:
            raise MechanicError("INVALID_PLAYBOOK", pillar=pillar, file=os.path.relpath(f, root), detail=str(e))
        dispatch = fm.get("dispatch_to")
        ok = isinstance(dispatch, list) and all(
            isinstance(d, str) and re.fullmatch(rf"gilberto-capability-{pillar}-[a-z0-9][a-z0-9-]*", d) for d in dispatch
        )
        if not ok:
            raise MechanicError("INVALID_PLAYBOOK", pillar=pillar, file=os.path.relpath(f, root), detail="dispatch_to must list gilberto-capability-%s-* skills" % pillar)
        steps += [d for d in dispatch if d not in steps]
    if not steps:
        raise MechanicError("INVALID_PLAYBOOK", pillar=pillar, detail="empty dispatch_to")
    return steps


def _load_chosen(path):
    try:
        with open(path) as f:
            c = json.load(f)
        return c if isinstance(c, dict) else {}
    except (OSError, ValueError):
        return {}


def _pillar_files(root, pillar):
    """-> (pending names, ignored [{file, reason}])."""
    d = os.path.join(root, pillar)
    names = sorted(os.listdir(d)) if os.path.isdir(d) else []
    pending, ignored = [], []
    for n in names:
        p = os.path.join(d, n)
        if n.startswith(".") or not os.path.isfile(p):
            continue
        if n.endswith(INGEST):
            if not os.path.isfile(p[: -len(INGEST)]):
                ignored.append({"file": f"{pillar}/{n[: -len(INGEST)]}", "reason": "ORPHAN_SIDECAR"})
        elif n == f"{pillar}.md" or any(n.endswith(x) and os.path.isfile(p[: -len(x)]) for x in SIDECARS):
            continue
        elif os.path.isfile(p + INGEST):
            pending.append(n)
        else:
            ignored.append({"file": f"{pillar}/{n}", "reason": "NO_SIDECAR"})
    return pending, ignored


def _scan(root, ingest):
    items, no_playbook, invalid, ignored = [], [], [], []
    for pillar in PILLARS:
        pending, ign = _pillar_files(root, pillar)
        ignored += ign
        if not pending:
            continue
        try:
            steps = _playbook(root, pillar)
        except MechanicError as e:
            invalid.append(e.as_dict())
            continue
        for n in pending:
            if steps is None:
                no_playbook.append(f"{pillar}/{n}")
                continue
            it = {"file": f"{pillar}/{n}", "pillar": pillar, "event": f"{pillar}-ingested", "steps": steps}
            chosen = _load_chosen(os.path.join(root, pillar, n + CHOSEN))
            if chosen:
                it["chosen"] = {k: chosen[k] for k in ("topic", "source", "entity", "template") if k in chosen}
            items.append(it)
    pending_refresh = os.path.exists(os.path.join(ingest, REFRESH))
    if (items or pending_refresh) and not _claim_run(ingest):
        return {"status": "skipped", "reason": "locked", "items": []}
    return {"status": "ok", "items": items, "noPlaybook": no_playbook, "invalid": invalid, "ignored": ignored, "refreshPending": pending_refresh}


def _source_known(root, pillar, source):
    return os.path.isfile(os.path.join(root, "anatomy", "playbooks", pillar, "sources", source + ".md")) or bool(
        glob.glob(os.path.join(glob.escape(root), pillar, "*", source))
    )


def _run_step(script, args, env):
    r = subprocess.run([sys.executable, script, *args], capture_output=True, text=True, env={**os.environ, **env})
    try:
        out = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        out = None
    if r.returncode != 0 or not isinstance(out, dict) or out.get("status") == "error":
        errs = out.get("errors") if isinstance(out, dict) else None
        err = errs[0] if errs and isinstance(errs[0], dict) else {"code": "STEP_FAILED", "detail": (r.stderr or f"exit {r.returncode}").strip()}
        return None, err
    return out, None


def _record_error(path, step, err):
    body = f"# Structure error: {err.get('code')}\n\n- file: {os.path.basename(path)}\n- step: {step}\n- detail: {json.dumps(err)}\n"
    atomic_write.atomic_write(path + ERROR, body)


def _save(path, chosen):
    atomic_write.atomic_write(path + CHOSEN, json.dumps(chosen) + "\n")


def _mark_refresh(ingest, steps):
    path = os.path.join(ingest, REFRESH)
    cur = _load_list(path)
    atomic_write.atomic_write(path, json.dumps(cur + [s for s in steps if s not in cur]) + "\n")


def _load_list(path):
    try:
        with open(path) as f:
            v = json.load(f)
        return [s for s in v if isinstance(s, str)] if isinstance(v, list) else []
    except (OSError, ValueError):
        return []


def _apply(a, root, ingest, env):
    pillar, _, name = a.file.partition("/")
    if pillar not in PILLARS or not name or "/" in name or name in (".", ".."):
        raise MechanicError("INVALID_PATH", input=a.file)
    path = vault_io.resolve(root, f"{pillar}/{name}")
    if not os.path.isfile(path):
        raise MechanicError("NOT_FOUND", input=a.file)
    if not os.path.isfile(path + INGEST):
        raise MechanicError("NOT_FOUND", input=a.file + INGEST)
    try:
        steps = _playbook(root, pillar)
    except MechanicError as e:
        return {"status": "error", "file": a.file, "written": [], "skipped": [], "errors": [e.as_dict()]}
    if steps is None:
        return {"status": "skipped", "file": a.file, "written": [], "skipped": [f"{a.file}: NO_PLAYBOOK"], "errors": []}

    for v in (a.topic, a.source, a.entity, a.template):
        if v is not None:
            validate.slug(v)
    chosen = _load_chosen(path + CHOSEN)  # chosen args win on re-run: no duplicate entity
    for k, v in (("topic", a.topic), ("source", a.source or DEFAULT_SOURCE), ("entity", a.entity), ("template", a.template or DEFAULT_TEMPLATE)):
        chosen.setdefault(k, v)
    if not chosen["topic"] or not chosen["entity"]:
        raise MechanicError("INVALID_ARGS", detail="--topic and --entity are required")
    if "resolved_topic" not in chosen and not _source_known(root, pillar, chosen["source"]):
        chosen["source"] = DEFAULT_SOURCE  # unattended: never confirm a new source
    chosen.setdefault("done", [])

    lock = _lock(ingest)
    if lock is None:
        return {"status": "skipped", "file": a.file, "written": [], "skipped": [f"{a.file}: locked"], "errors": []}
    try:
        return _dispatch(a.file, path, pillar, root, ingest, env, steps, chosen)
    finally:
        lock.close()


def _dispatch(file, path, pillar, root, ingest, env, steps, chosen):
    written, skipped = [], []

    def fail(step, err):
        _record_error(path, step, err)
        return {"status": "error", "file": file, "written": written, "skipped": skipped, "errors": [{**err, "step": step}]}

    scripts = {}
    for s in steps:
        op = _op(pillar, s)
        if op not in OPS:
            return fail(s, {"code": "UNSUPPORTED_STEP", "detail": f"{s}: op {op!r} not in {list(OPS)}"})
        if op != "refresh-index" and s not in chosen["done"]:
            scripts[s] = _find_skill(env, s)
            if scripts[s] is None:
                return fail(s, {"code": "STEP_MISSING", "detail": f"skill {s} not installed"})
    _save(path, chosen)

    for s in steps:
        op = _op(pillar, s)
        if op == "refresh-index":
            continue  # deferred: once per run, at `finish`
        if s in chosen["done"]:
            skipped.append(f"{s}: skipped (idempotent)")
            continue
        topic = chosen.get("resolved_topic", chosen["topic"])
        if op == "archive":
            args = [f"--topic={topic}", f"--source={chosen['source']}", f"--entity={chosen['entity']}", f"--template={chosen['template']}"]
        else:
            args = [f"--topic={topic}", f"--source={chosen['source']}", f"--entity={chosen['entity']}", f"--file={path}"]
        out, err = _run_step(scripts[s], args, env)
        if err:
            return fail(s, err)
        written += [w for w in out.get("written", []) if isinstance(w, str)]
        skipped += [f"{s}: {w}" for w in out.get("skipped", [])]
        if op == "archive":
            pat = re.compile(rf"^{pillar}/([^/]+)/{re.escape(chosen['source'])}/{re.escape(chosen['entity'])}(?:/{re.escape(chosen['entity'])})?\.md$")
            for p in out.get("written", []) + out.get("skipped", []):
                m = isinstance(p, str) and pat.match(p)
                if m:
                    chosen["resolved_topic"] = m.group(1)
        chosen["done"].append(s)
        _save(path, chosen)

    removed = []
    if not any(_op(pillar, s) == "archive-source" and s in chosen["done"] for s in steps):
        skipped.append(f"{file}: kept (no archive-source step completed)")
    else:
        for p in (path, path + INGEST, path + ERROR, path + CHOSEN):
            if os.path.exists(p):
                os.unlink(p)
                removed.append(os.path.relpath(p, root))
    _mark_refresh(ingest, [s for s in steps if _op(pillar, s) == "refresh-index"])
    return {"status": "ok", "file": file, "written": written, "skipped": skipped, "errors": [], "removed": removed}


def _finish(root, ingest, env):
    marker = os.path.join(ingest, REFRESH)
    steps = _load_list(marker)
    if not steps:
        _release_run(ingest)
        return {"status": "ok", "written": [], "skipped": [], "errors": []}
    lock = _lock(ingest)
    if lock is None:
        return {"status": "skipped", "reason": "locked", "written": [], "skipped": [], "errors": []}
    try:
        written, skipped, errors, left = [], [], [], []
        for s in steps:
            script = _find_skill(env, s)
            out, err = _run_step(script, [], env) if script else (None, {"code": "STEP_MISSING", "detail": f"skill {s} not installed"})
            if err:
                errors.append({**err, "step": s})
                left.append(s)
                continue
            written += [w for w in out.get("written", []) if isinstance(w, str)]
            skipped += [f"{s}: {w}" for w in out.get("skipped", [])]
        if left:
            atomic_write.atomic_write(marker, json.dumps(left) + "\n")
        else:
            os.unlink(marker)
        _release_run(ingest)
        return {"status": "error" if errors else "ok", "written": written, "skipped": skipped, "errors": errors}
    finally:
        lock.close()


def main(argv=None, env=None):
    argv = sys.argv[1:] if argv is None else argv
    env = os.environ if env is None else env
    try:
        a = _parse(argv)
        root = vault_io.vault_root(env)
        ingest = vault_io.resolve(root, "_ingest")
        if not os.path.isdir(ingest):
            raise MechanicError("NOT_FOUND", input="_ingest")
        if a.cmd == "scan":
            out = _scan(root, ingest)
        elif a.cmd == "finish":
            out = _finish(root, ingest, env)
        else:
            out = _apply(a, root, ingest, env)
    except MechanicError as e:
        result.log(f"error: {e.code}")
        result.emit("error", errors=[e.as_dict()])
        return 1
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
