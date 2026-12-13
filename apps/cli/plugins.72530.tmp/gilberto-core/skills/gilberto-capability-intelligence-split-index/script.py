import importlib.util
import os
import re
import sys

SKILLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, SKILLS)

from _lib import result  # noqa: E402

DEFAULT = 200
KEY = "index-max-entries"
DATED = re.compile(r"\d{4}-\d{2}-\d{2}")
DATE_LENGTHS = (4, 7, 10)


def threshold(root, key, default):
    """`anatomy/preferences.md > ## Thresholds` `<key>` (int >= 1), else `default` (logged)."""
    line_re = re.compile(rf"^(?:[-*][ \t]+)?(?:`{re.escape(key)}:[ \t]*(\S+?)`(?:[ \t].*)?|{re.escape(key)}:[ \t]*(\S+)[ \t]*)$")
    try:
        with open(os.path.join(root, "anatomy", "preferences.md"), encoding="utf-8") as f:
            lines = f.read().splitlines()
    except (OSError, UnicodeDecodeError):
        result.log(f"{key} unreadable; default {default}")
        return default
    in_section = False
    for line in lines:
        if line.startswith("## "):
            in_section = line.strip() == "## Thresholds"
        elif in_section:
            m = line_re.match(line.strip())
            if m:
                raw = m.group(1) or m.group(2)
                if re.fullmatch(r"[0-9]+", raw) and int(raw) >= 1:
                    return int(raw)
                result.log(f"invalid {key} '{raw}'; default {default}")
                return default
    result.log(f"{key} absent; default {default}")
    return default


def max_entries(root):
    return threshold(root, KEY, DEFAULT)


def _key(slug, step):
    if DATED.match(slug):
        return slug[: DATE_LENGTHS[step] if step < len(DATE_LENGTHS) else step + 8]
    return slug[: step + 1]


def _name(key, group):
    """Undated key shaped like a dated key (YYYY, YYYY-MM) gets ~: the name depends on the slug alone, never on other entities."""
    return key + "~" if not DATED.match(group[0]) and re.fullmatch(r"\d{4}(-\d{2})?", key) else key


def count(node):
    if isinstance(node, str):
        return 1
    return len(node) if isinstance(node, list) else sum(map(count, node.values()))


def _split(entities, n, parent, step):
    if len(entities) <= n:
        return entities
    groups = {}
    for e in entities:
        groups.setdefault(_key(e, step), []).append(e)
    direct = groups.pop(parent, [])  # slug equal to the bucket key: listed beside its sub-buckets
    node = {_name(k, v): _split(v, n, k, step + 1) for k, v in sorted(groups.items())}
    node.update({"=" + e: e for e in direct})
    return node


def _unique(node, used):
    """Note names share one flat namespace per source: rename (suffix ~) any repeated key, deterministically."""
    if not isinstance(node, dict):
        return node
    out = {}
    for k, v in node.items():
        while k in used:
            k += "~"
        used.add(k)
        out[k] = _unique(v, used)
    return out


def plan(entities, n):
    """-> (list | {key: list | dict | entity}, unsplittable keys: always empty). Keys come from the slug only; pure, no I/O."""
    return _unique(_split(sorted(entities), n, None, 0), set()), set()


PROG = "gilberto-capability-intelligence-split-index"


def main(argv=None, env=None):
    """Same full split-aware refresh as refresh-index (one writer, one transaction), same JSON contract."""
    spec = importlib.util.spec_from_file_location("capability_refresh_index", os.path.join(SKILLS, "gilberto-capability-intelligence-refresh-index", "script.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return result.run(lambda a, e: mod._run(a, e, prog=PROG), sys.argv[1:] if argv is None else argv, os.environ if env is None else env)


if __name__ == "__main__":
    sys.exit(main())
