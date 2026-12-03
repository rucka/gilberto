import datetime
import importlib.util
import json
import math
import os
import re
import shutil
import sys

SKILLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, SKILLS)

from _lib import frontmatter, result, validate, vault_io  # noqa: E402
from _lib.atomic_write import Transaction  # noqa: E402
from _lib.result import MechanicError  # noqa: E402

PILLAR = "projects"
UNCATEGORIZED = "_uncategorized"
VOLATILE = ("created", "updated", "original")
KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")
THRESHOLD = 0.7


def _vault_new():
    spec = importlib.util.spec_from_file_location("mechanic_vault_new", os.path.join(SKILLS, "mechanic-vault-new", "script.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _parse(argv):
    p = result.ArgParser(prog="gilberto-capability-projects-archive")
    for k in ("sub", "entity", "template", "classification", "confidence", "threshold", "source", "pillar", "name"):
        p.add_argument(f"--{k}")
    p.add_argument("--frontmatter", default="{}")
    p.add_argument("--confirm-sub", action="store_true")
    p.add_argument("--interactive", action="store_true")
    return p.parse_args(argv)


def _ratio(raw, default=None):
    if raw is None:
        return default
    try:
        v = float(raw)
    except ValueError:
        v = math.nan
    if not 0 <= v <= 1:
        raise MechanicError("INVALID_ARGS", reason="--confidence/--threshold must be a number in [0, 1]", input=raw)
    return v


def _sources(root):
    return os.path.join(root, f"anatomy/playbooks/{PILLAR}/sources")


def _known_sub(root, sub):
    return os.path.isfile(os.path.join(_sources(root), f"{sub}.md")) or os.path.isdir(os.path.join(root, PILLAR, sub))


def _route(root, classification):
    """Sub for a classification from the routing config: `<sub>.md` named like it, or listing it in `classifications`."""
    try:
        files = sorted(os.listdir(_sources(root)))
    except OSError:
        return None
    subs = [f[:-3] for f in files if f.endswith(".md") and validate.SLUG.fullmatch(f[:-3])]
    if classification in subs:
        return classification
    for sub in subs:
        try:
            with open(os.path.join(_sources(root), f"{sub}.md"), encoding="utf-8") as f:
                fm, _ = frontmatter.parse(f.read())
        except (OSError, MechanicError, ValueError):
            continue
        cls = fm.get("classifications")
        cls = [cls] if isinstance(cls, str) else cls if isinstance(cls, list) else []
        if classification and classification in cls:
            return sub
    return None


def _resolve(root, a, confidence, threshold):
    """-> (sub, None) when routed, (None, reason) when not."""
    if a.sub is not None:
        return (a.sub, None) if a.confirm_sub or _known_sub(root, a.sub) else (None, "unknown-sub")
    if a.classification is None:
        return None, "unknown-sub"
    if confidence is not None and confidence < threshold:
        return None, "low-confidence"
    sub = _route(root, a.classification)
    return (sub, None) if sub else (None, "unknown-sub")


def _ingest(a, root):
    """gilberto-process-ingest dispatch: copy --source bytes to projects/<name>, never overwrite."""
    if a.pillar != PILLAR or not a.source or not os.path.isabs(a.source) or not os.path.isfile(a.source):
        raise MechanicError("INVALID_ARGS", input=a.source)
    if a.name != os.path.basename(a.name) or a.name in ("", ".", ".."):
        raise MechanicError("INVALID_PATH", input=a.name)
    rel = f"{PILLAR}/{a.name}"
    dest = vault_io.resolve(root, rel)
    if os.path.lexists(dest):
        raise MechanicError("CONFLICT", path=rel)
    tmp = f"{dest}.tmp.{os.getpid()}"
    try:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copyfile(a.source, tmp)
        os.link(tmp, dest)
    except FileExistsError:
        raise MechanicError("CONFLICT", path=rel)
    except OSError as e:
        raise MechanicError("WRITE_FAILED", path=rel, detail=str(e))
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return [rel], []


def _propose(root, a, reason, confidence):
    rel = f"{PILLAR}/.{a.entity}.proposal.json"
    data = {"entity": a.entity, "sub": a.sub, "classification": a.classification, "confidence": confidence, "reason": reason}
    try:
        with Transaction() as t:
            t.write(vault_io.resolve(root, rel), json.dumps(data) + "\n")
    except OSError as e:
        raise MechanicError("WRITE_FAILED", path=rel, error=str(e), rolledBack=True)
    result.log(f"{reason}: proposal written to {rel}; ask the user, re-run with --sub=<sub> [--confirm-sub]")
    return [rel], [], {"status": "proposal", "proposal": data}


def _run(argv, env):
    a = _parse(argv)
    root = vault_io.vault_root(env)
    if a.name is not None:
        return _ingest(a, root)
    if a.entity is None or a.template is None:
        raise MechanicError("INVALID_ARGS", reason="--entity and --template required")
    for v in (a.sub, a.entity, a.template):
        if v is not None:
            validate.slug(v)
    vn = _vault_new()
    supplied = vn._supplied(a.frontmatter)
    bad = [k for k in supplied if not KEY.fullmatch(k)]
    if bad:
        raise MechanicError("INVALID_FRONTMATTER", reason=f"invalid key {bad[0]!r}")
    confidence, threshold = _ratio(a.confidence), _ratio(a.threshold, THRESHOLD)
    validate.pillar(root, PILLAR)

    sub, reason = _resolve(root, a, confidence, threshold)
    if sub is None and a.interactive:
        vn.render(root, PILLAR, a.template, {"sub": [], **supplied}, "")
        return _propose(root, a, reason, confidence)
    if sub is None:
        result.log(f"{reason}; placing under {PILLAR}/{UNCATEGORIZED}/")
    folder = sub or UNCATEGORIZED
    supplied = {"sub": [sub] if sub else [], **supplied}

    rel = f"{PILLAR}/{folder}/{a.entity}.md"
    note = vault_io.resolve(root, rel)
    promoted = f"{PILLAR}/{folder}/{a.entity}/{a.entity}.md"
    if not os.path.exists(note) and os.path.isfile(vault_io.resolve(root, promoted)):
        rel, note = promoted, vault_io.resolve(root, promoted)
    want_fm, want_body = vn.render(root, PILLAR, a.template, supplied, "")
    if os.path.exists(note):
        with open(note, encoding="utf-8") as f:
            have_fm, have_body = frontmatter.parse(f.read())
        strip = lambda fm: {k: v for k, v in fm.items() if k not in VOLATILE}
        if strip(have_fm) != strip(want_fm) or have_body != want_body:
            raise MechanicError("CONFLICT", path=rel)
        result.log("skipped (idempotent)")
        return [], [rel]
    today = datetime.date.today().isoformat()
    fm, body = vn.render(root, PILLAR, a.template, supplied, today)
    written = []
    try:
        with Transaction() as t:
            t.mkdir(os.path.dirname(note))
            written += [os.path.relpath(d, root) for d in t.dirs]
            t.write(note, frontmatter.dump(fm, body))
            written.append(rel)
    except OSError as e:
        result.log(f"write failed ({e}); rolled back")
        raise MechanicError("WRITE_FAILED", error=str(e), rolledBack=True)
    return written, []


def main(argv=None, env=None):
    return result.run(_run, sys.argv[1:] if argv is None else argv, os.environ if env is None else env)


if __name__ == "__main__":
    sys.exit(main())
