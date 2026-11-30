import importlib.util
import os
import re
import sys

SKILLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, SKILLS)

from _lib import result  # noqa: E402

DEFAULT = 200
KEY = "index-max-entries"
THRESHOLD_LINE = re.compile(rf"^(?:[-*][ \t]+)?(?:`{KEY}:[ \t]*(\S+?)`(?:[ \t].*)?|{KEY}:[ \t]*(\S+)[ \t]*)$")
DATED = re.compile(r"\d{4}-\d{2}-\d{2}")
DATE_LENGTHS = (4, 7, 10)


def max_entries(root):
    """`anatomy/preferences.md > ## Thresholds` index-max-entries (int >= 1), else DEFAULT (logged)."""
    try:
        with open(os.path.join(root, "anatomy", "preferences.md"), encoding="utf-8") as f:
            lines = f.read().splitlines()
    except (OSError, UnicodeDecodeError):
        result.log(f"{KEY} unreadable; default {DEFAULT}")
        return DEFAULT
    in_section = False
    for line in lines:
        if line.startswith("## "):
            in_section = line.strip() == "## Thresholds"
        elif in_section:
            m = THRESHOLD_LINE.match(line.strip())
            if m:
                raw = m.group(1) or m.group(2)
                if re.fullmatch(r"[0-9]+", raw) and int(raw) >= 1:
                    return int(raw)
                result.log(f"invalid {KEY} '{raw}'; default {DEFAULT}")
                return DEFAULT
    result.log(f"{KEY} absent; default {DEFAULT}")
    return DEFAULT


def _key(slug, step):
    if DATED.match(slug):
        return slug[: DATE_LENGTHS[step] if step < len(DATE_LENGTHS) else step + 8]
    return slug[: step + 1]


def count(node):
    return len(node) if isinstance(node, list) else sum(map(count, node.values()))


def _split(entities, n, parent, step, bad):
    if len(entities) <= n:
        return entities
    groups = {}
    for e in entities:
        groups.setdefault(_key(e, step), []).append(e)
    if parent in groups:
        bad.add(parent)
        return entities
    return {k: _split(v, n, k, step + 1, bad) for k, v in sorted(groups.items())}


def plan(entities, n):
    """-> (list | {key: list | dict}, unsplittable keys). Keys come from the slug only; pure, no I/O."""
    bad = set()
    return _split(sorted(entities), n, None, 0, bad), bad


PROG = "gilberto-capability-intelligence-split-index"


def main(argv=None, env=None):
    """Same full split-aware refresh as refresh-index (one writer, one transaction), same JSON contract."""
    spec = importlib.util.spec_from_file_location("capability_refresh_index", os.path.join(SKILLS, "gilberto-capability-intelligence-refresh-index", "script.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return result.run(lambda a, e: mod._run(a, e, prog=PROG), sys.argv[1:] if argv is None else argv, os.environ if env is None else env)


if __name__ == "__main__":
    sys.exit(main())
