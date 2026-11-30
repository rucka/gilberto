import importlib.util
import os
import sys

SKILLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, SKILLS)

from _lib import result, validate  # noqa: E402
from _lib.result import MechanicError  # noqa: E402

PILLAR = "intelligence"


def _load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), os.path.join(SKILLS, name, "script.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _parse(argv):
    p = result.ArgParser(prog="gilberto-capability-intelligence-promote")
    for k in ("topic", "source", "entity"):
        p.add_argument(f"--{k}")
    return p.parse_args(argv)


def _run(argv, env):
    """-> (written, skipped, error|None): promote the entity, then refresh the index (skipped on a promote error)."""
    a = _parse(argv)
    for v in (a.topic, a.source, a.entity):
        if v is None:
            raise MechanicError("INVALID_ARGS", reason="--topic, --source, --entity required")
        validate.slug(v)
    if a.entity == a.source:
        raise MechanicError("ENTITY_NOT_FOUND", path=f"{PILLAR}/{a.topic}/{a.source}/{a.entity}.md")
    written, skipped = _load("mechanic-vault-promote")._run([f"--path={PILLAR}/{a.topic}/{a.source}/{a.entity}.md"], env)
    try:
        w, s = _load("gilberto-capability-intelligence-refresh-index")._run([], env)
    except MechanicError as e:
        result.log(f"error: {e.code}; promote kept, re-run to heal the index")
        return written, skipped, e
    return [*written, *w], [*skipped, *s], None


def main(argv=None, env=None):
    try:
        written, skipped, err = _run(sys.argv[1:] if argv is None else argv, os.environ if env is None else env)
    except MechanicError as e:
        result.log(f"error: {e.code}")
        result.emit("error", errors=[e.as_dict()])
        return 1
    if err:
        result.emit("error", written, skipped, [err.as_dict()])
        return 1
    result.emit("skipped" if skipped and not written else "ok", written, skipped)
    return 0


if __name__ == "__main__":
    sys.exit(main())
