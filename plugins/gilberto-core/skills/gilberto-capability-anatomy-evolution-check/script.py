import collections
import datetime
import glob
import importlib.util
import json
import os
import re
import subprocess
import sys
from urllib.parse import urlsplit

SKILLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, SKILLS)

from _lib import anatomy_io, frontmatter, playbook, result, validate, vault_io  # noqa: E402
from _lib.atomic_write import Transaction, atomic_write  # noqa: E402
from _lib.result import MechanicError  # noqa: E402
from _lib.url_validate import validate_url  # noqa: E402

START, END = "<!-- gilberto:evolve -->", "<!-- /gilberto:evolve -->"
PILLAR, UNCATEGORIZED = "intelligence", "_uncategorized"
PREFS = "anatomy/preferences.md"
ITEM = re.compile(r"^- (\S+) `([^`]+)` — (\d+) <!-- gilberto:evolve-item (.*) -->$")
ACCEPT = re.compile(r"^  - \[([ xX])\] accept(?: — error: \S+)?$")
REJECT = re.compile(r"^  - \[([ xX])\] reject$")
# kind -> (required keys, optional keys): the only stored keys ever passed to a mechanic
WHITELIST = {
    "topic": (("slug",), ("seed",)),
    "source": (("type", "url", "cadence", "target-pillar", "target-topic"), ()),
    "playbook": (("domain", "event", "mode", "frontmatter"), ()),
}


def _load(name, folder):
    spec = importlib.util.spec_from_file_location(name, os.path.join(SKILLS, folder, "script.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _date(raw):
    try:
        if len(raw) != 10:
            raise ValueError
        return datetime.date.fromisoformat(raw)
    except ValueError:
        raise ValueError(f"invalid date: {raw}")


def _note_rel(d):
    return f"journey/{d:%Y}/{d:%m}/{d.isoformat()}.md"


def _read(root, rel):
    try:
        with open(vault_io.resolve(root, rel), encoding="utf-8", newline="") as f:
            return f.read()
    except FileNotFoundError:
        return None
    except UnicodeDecodeError:
        raise MechanicError("INVALID_ENCODING", path=rel)


def _span(text, rel):
    """-> (start, end) of the managed block, or None; unpaired/duplicate/inverted markers raise."""
    if text.count(START) != 1 or text.count(END) != 1 or text.index(START) > text.index(END):
        if text.count(START) or text.count(END):
            raise MechanicError("INVALID_EVOLVE_BLOCK", path=rel)
        return None
    return text.index(START), text.index(END) + len(END)


def _items(lines, keep_bad=False):
    """-> [{i, j, kind, key, raw}] ; j = end (exclusive) of the item's sub-lines. Unparseable item lines are logged."""
    out = []
    for i, line in enumerate(lines):
        if "<!-- gilberto:evolve-item" not in line:
            continue
        m = ITEM.match(line)
        j = i + 1
        while j < len(lines) and lines[j].startswith("  - "):
            j += 1
        if not m:
            result.log(f"INVALID_PROPOSAL: {line.strip()}")
            if keep_bad:
                out.append({"i": i, "j": j, "kind": None})
            continue
        out.append({"i": i, "j": j, "kind": m.group(1), "key": m.group(2), "raw": m.group(4)})
    return out


def _args(it):
    """Whitelisted mechanic argv from the stored JSON, or None (INVALID_PROPOSAL logged)."""
    try:
        data = json.loads(it["raw"])
        req, opt = WHITELIST[it["kind"]]
        argv = []
        for k in (*req, *opt):
            if k not in data:
                if k in req:
                    raise ValueError(f"missing {k}")
                continue
            v = data[k]
            if k == "frontmatter":
                v = json.dumps(v, separators=(",", ":"))
            elif not isinstance(v, str):
                raise ValueError(f"{k} not a string")
            argv.append(f"--{k}={v}")
        return argv
    except (ValueError, KeyError, TypeError, AttributeError):
        result.log(f"INVALID_PROPOSAL: {it['kind']}:{it['key']}")
        return None


def _find_skill(env, name):
    base = env.get("GILBERTO_SKILLS_DIR") or os.path.join(env.get("HOME", os.path.expanduser("~")), ".claude", "plugins")
    hits = sorted(glob.glob(os.path.join(base, "**", "skills", name, "script.py"), recursive=True))
    return hits[0] if hits else None


def _mechanic(env, kind, argv):
    """-> (ok, code). Runs mechanic-forge-<kind> with list args, no shell."""
    script = _find_skill(env, f"mechanic-forge-{kind}")
    if script is None:
        return False, "MECHANIC_MISSING"
    try:
        r = subprocess.run([sys.executable, script, *argv], capture_output=True, text=True, env={**os.environ, **env}, timeout=120)
    except subprocess.TimeoutExpired:
        return False, "MECHANIC_FAILED"
    try:
        out = json.loads(r.stdout)
    except ValueError:
        out = None
    if r.returncode == 0 and out and out.get("status") in ("ok", "skipped"):
        return True, None
    errs = (out or {}).get("errors") or []
    return False, (errs[0].get("code") if errs and isinstance(errs[0], dict) else None) or "MECHANIC_FAILED"


def _process_block(block, date, env, seen, applied, rejected):
    """Apply decided items of one note's block -> new block text."""
    lines = block.replace("\r\n", "\n").split("\n")
    out, pos = [], 0
    for it in _items(lines):
        subs = lines[it["i"] + 1 : it["j"]]
        am = ACCEPT.match(subs[0]) if len(subs) == 2 else None
        rm = REJECT.match(subs[1]) if am else None
        if not (am and rm):
            continue
        a, r = am.group(1) != " ", rm.group(1) != " "
        ident = f"{it['kind']}:{it['key']}"
        if a and r:
            result.log(f"ambiguous (accept and reject ticked): {ident}")
            continue
        if not (a or r) or ident in seen:
            continue
        argv = _args(it)
        if argv is None:
            continue
        seen.add(ident)
        new = None
        if r:
            rejected.append(ident)
            applied.append({"kind": it["kind"], "key": it["key"], "outcome": "rejected"})
            new = [f"  - rejected {date}"]
        else:
            ok, code = _mechanic(env, it["kind"], argv)
            if ok:
                applied.append({"kind": it["kind"], "key": it["key"], "outcome": "applied"})
                new = [f"  - accepted {date}"]
            else:
                applied.append({"kind": it["kind"], "key": it["key"], "outcome": f"error: {code}"})
                new = [f"  - [x] accept — error: {code}", subs[1]]
        out += lines[pos : it["i"] + 1] + new
        pos = it["j"]
    out += lines[pos:]
    text = "\n".join(out)
    return text.replace("\n", "\r\n") if "\r\n" in block else text


def _silence(prefs):
    m = re.search(r"^## Silence[ \t]*\r?$", prefs or "", re.M)
    if not m:
        return set()
    end = re.compile(r"^## ", re.M).search(prefs, m.end())
    body = prefs[m.end() : end.start() if end else len(prefs)]
    return {x.group(1) for x in re.finditer(r"^-\s+evolve-reject:\s+(\S+)\s*$", body, re.M)}


def _add_silence(prefs, idents, date):
    text = prefs or ""
    todo = [i for i in dict.fromkeys(idents) if i not in _silence(text)]
    if not todo:
        return prefs
    add = "".join(f"- evolve-reject: {i}\n" for i in todo)
    m = re.search(r"^## Silence[ \t]*\r?$", text, re.M)
    if not m:
        sep = "" if not text or text.endswith("\n\n") else ("\n" if text.endswith("\n") else "\n\n")
        return f"{text}{sep}## Silence\n\n{add}"
    nxt = re.compile(r"^## ", re.M).search(text, m.end())
    end = nxt.start() if nxt else len(text)
    body = text[m.end() : end]
    stripped = body.rstrip("\n")
    tail = body[len(stripped) :] or "\n"
    new = text[: m.end()] + stripped + "\n" + add.rstrip("\n") + tail + text[end:]
    return frontmatter.set_key(new, "updated", date) if new.startswith("---\n") else new


def _registered_topics(root):
    try:
        text = anatomy_io.read(root, anatomy_io.TOPICS)
    except MechanicError:
        result.log("topics registry unreadable")
        return set()
    rows = [l for l in text.split("\n") if l.startswith("|")][2:]
    return {anatomy_io._cell(l) for l in rows}


def _tags(fm):
    v = fm.get("tags", [])
    v = [v] if isinstance(v, str) else v
    return {t for t in v if isinstance(t, str)} if isinstance(v, list) else set()


def _detect(root, n, silenced):
    ri = _load("capability_refresh_index", "gilberto-capability-intelligence-refresh-index")
    fs = _load("mechanic_forge_source", "mechanic-forge-source")
    registered = _registered_topics(root)
    pillar = vault_io.resolve(root, PILLAR)
    tag_count = collections.Counter()
    hosts = collections.defaultdict(list)  # host -> [(url, topic)]
    for folder in [*(t for t in ri._dirs(pillar) if not t.startswith("_")), UNCATEGORIZED]:
        base = os.path.join(pillar, folder)
        for s, ents in (ri._scan(base) if os.path.isdir(base) else {}).items():
            for e in ents:
                try:
                    with open(os.path.join(base, s, f"{ri._target(e)}.md"), encoding="utf-8") as f:
                        fm, _ = frontmatter.parse(f.read())
                except (OSError, UnicodeDecodeError):
                    result.log(f"unreadable entity: {PILLAR}/{folder}/{s}/{ri._target(e)}")
                    continue
                if folder == UNCATEGORIZED:
                    tag_count.update(_tags(fm))
                orig = fm.get("original")
                if s == "ingest" and isinstance(orig, str):
                    try:
                        validate_url(orig)
                    except MechanicError:
                        continue
                    hosts[urlsplit(orig).hostname.lower()].append((orig, folder))
    props = {}
    for t, c in tag_count.items():
        if c >= n and validate.SLUG.fullmatch(t) and t not in registered:
            props[("topic", t)] = (c, {"slug": t, "seed": PILLAR})
    known = set()
    sdir = os.path.join(root, "anatomy", "playbooks", PILLAR, "sources")
    for name in sorted(os.listdir(sdir)) if os.path.isdir(sdir) else []:
        if name.endswith(".md"):
            try:
                with open(os.path.join(sdir, name), encoding="utf-8") as f:
                    known |= {urlsplit(u).hostname for u in fs._known(f.read())}
            except (OSError, UnicodeDecodeError):
                result.log(f"unreadable source registry: {name}")
    for h, items in hosts.items():
        if len(items) < n or h in known:
            continue
        topics = collections.Counter(t for _, t in items if t in registered)
        if not topics:
            result.log(f"no registered topic for host {h}; source not proposed")
            continue
        best = min(topics, key=lambda t: (-topics[t], t))
        schemes = collections.Counter(urlsplit(u).scheme.lower() for u, _ in items)
        scheme = min(schemes, key=lambda s: (-schemes[s], s))
        url = f"{scheme}://{h}"
        props[("source", url)] = (len(items), {"type": "http", "url": url, "cadence": "weekly", "target-pillar": PILLAR, "target-topic": best})
    for p in validate.PILLARS:
        d = os.path.join(root, p)
        if not os.path.isdir(d):
            continue
        c = sum(
            1 for e in os.scandir(d)
            if e.is_file() and not e.name.startswith(".") and not e.name.endswith(".ingest.json") and os.path.isfile(os.path.join(d, e.name + ".ingest.json"))
        )
        ev = f"{p}-ingested"
        if c >= n and not playbook.files(root, "structure", ev):
            fm = {"triggers": [{"event": ev}], "dispatch_to": [f"gilberto-capability-{p}-archive"], "silence_learned": []}
            props[("playbook", p)] = (c, {"domain": "structure", "event": ev, "mode": "core", "frontmatter": fm})
    keep = {k: v for k, v in props.items() if f"{k[0]}:{k[1]}" not in silenced}
    return sorted(keep.items(), key=lambda kv: f"{kv[0][0]}:{kv[0][1]}")


def _block(props, old_subs, kept=()):
    rows = []
    if not props:
        body = "_no evolution proposals_" if not kept else ""
    else:
        for (kind, key), (count, args) in props:
            raw = json.dumps(args, sort_keys=True, separators=(",", ":"), ensure_ascii=False).replace(">", "\\u003e")
            subs = old_subs.get(f"{kind}:{key}") or ["  - [ ] accept", "  - [ ] reject"]
            rows.append("\n".join([f"- {kind} `{key}` — {count} <!-- gilberto:evolve-item {raw} -->", *subs]))
        body = "\n".join(rows)
    if kept:
        body = "\n".join(filter(None, [body, *kept]))
    return f"{START}\n### Evolution proposals\n\n{body}\n{END}"


def _place(text, block):
    """Insert the block at the end of `## Summary` (section appended when absent)."""
    eol = "\r\n" if "\r\n" in text else "\n"
    block = block.replace("\n", eol)
    m = re.search(r"^## Summary[ \t]*\r?$", text, re.M)
    if not m:
        sep = "" if not text or text.endswith(eol * 2) else (eol if text.endswith("\n") else eol * 2)
        return f"{text}{sep}## Summary{eol}{eol}{block}{eol}"
    nxt = re.compile(r"^## ", re.M).search(text, m.end())
    end = nxt.start() if nxt else len(text)
    stripped = text[:end].rstrip("\r\n")
    tail = text[len(stripped) : end] or eol
    if nxt and tail.count("\n") < 2:
        tail = eol * 2
    return f"{stripped}{eol}{eol}{block}{tail}{text[end:]}"


def _run(argv, env):
    parser = result.ArgParser(prog="gilberto-capability-anatomy-evolution-check")
    parser.add_argument("--date", type=_date, default=None)
    args = parser.parse_args(argv)
    today = args.date or datetime.date.today()
    iso = today.isoformat()
    root = vault_io.vault_root(env)
    sp = _load("capability_split_index", "gilberto-capability-intelligence-split-index")
    n = sp.threshold(root, "evolve-min-pattern-frequency", 3)
    days = sp.threshold(root, "evolve-lookback-days", 7)

    rel = _note_rel(today)
    texts = {rel: _read(root, rel)}
    if texts[rel] is None:
        raise MechanicError("NOTE_NOT_FOUND", path=rel)
    _span(texts[rel], rel)
    for k in range(1, days + 1):
        r = _note_rel(today - datetime.timedelta(days=k))
        try:
            t = _read(root, r)
            if t is not None:
                _span(t, r)
                texts[r] = t
        except MechanicError as e:
            result.log(f"{e.code}: {r}; skipped")
    originals = dict(texts)

    seen, applied, rejected = set(), [], []
    for r in sorted(texts, reverse=True):  # newest note wins
        sp_ = _span(texts[r], r)
        if sp_:
            a, b = sp_
            texts[r] = texts[r][:a] + _process_block(texts[r][a:b], iso, env, seen, applied, rejected) + texts[r][b:]

    prefs = _read(root, PREFS)
    new_prefs = _add_silence(prefs, rejected, iso) if rejected else prefs

    props = _detect(root, n, _silence(new_prefs))
    old_subs, kept = {}, []
    sp_ = _span(texts[rel], rel)
    if sp_:
        lines = texts[rel][sp_[0] : sp_[1]].replace("\r\n", "\n").split("\n")
        for it in _items(lines, True):
            subs = lines[it["i"] + 1 : it["j"]]
            if it["kind"] is None or _args(it) is None:  # INVALID_PROPOSAL: carried verbatim, never re-derived
                kept.append("\n".join(lines[it["i"] : it["j"]]))
            elif len(subs) == 2 and ACCEPT.match(subs[0]) and REJECT.match(subs[1]):
                old_subs[f"{it['kind']}:{it['key']}"] = subs
    block = _block(props, old_subs, kept)
    cur = texts[rel]
    if sp_:
        eol = "\r\n" if "\r\n" in cur[sp_[0] : sp_[1]] else "\n"
        merged = cur[: sp_[0]] + block.replace("\n", eol) + cur[sp_[1] :]
    else:
        merged = _place(cur, block)
    texts[rel] = merged
    if merged != originals[rel] and merged.startswith(("---\n", "---\r\n")):
        texts[rel] = frontmatter.set_key(merged, "updated", iso)

    written = [r for r in sorted(texts) if texts[r] != originals[r]]
    skipped = [] if rel in written else [rel]
    out = {
        "proposals": [{"kind": k, "key": key, "count": c} for (k, key), (c, _) in props],
        "applied": applied,
    }
    changes = {r: (originals[r], texts[r]) for r in written}
    if new_prefs != prefs:
        changes[PREFS] = (prefs, new_prefs)
        written.append(PREFS)
    if not written:
        result.log("skipped (idempotent)")
        return [], skipped, out
    try:
        with Transaction() as t:
            for r, (_, new) in changes.items():
                p = vault_io.resolve(root, r)
                t.mkdir(os.path.dirname(p))
                t.write(p, new)
    except OSError as e:
        for r, (old, _) in changes.items():
            if old is not None:
                try:
                    atomic_write(vault_io.resolve(root, r), old)
                except OSError:
                    pass
        result.log(f"write failed ({e}); rolled back")
        raise MechanicError("WRITE_FAILED", error=str(e), rolledBack=True)
    return written, skipped, out


def main(argv=None, env=None):
    return result.run(_run, sys.argv[1:] if argv is None else argv, os.environ if env is None else env)


if __name__ == "__main__":
    sys.exit(main())
