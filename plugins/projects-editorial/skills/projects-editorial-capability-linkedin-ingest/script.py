import csv
import io
import json
import os
import sys
from datetime import datetime

_HERE = os.path.dirname(os.path.abspath(__file__))


def _core_skills():
    for d in (os.environ.get("GILBERTO_CORE_SKILLS"), os.path.join(_HERE, "..", "..", "..", "gilberto-core", "skills")):
        if d and os.path.isfile(os.path.join(d, "_lib", "result.py")):
            return d


_core = _core_skills()
if _core:
    sys.path.insert(0, _core)
try:
    from _lib import result  # noqa: E402
    from _lib.atomic_write import Transaction, atomic_write  # noqa: E402
    from _lib.result import ArgParser, MechanicError  # noqa: E402
except ImportError:
    print(json.dumps({"status": "error", "written": [], "skipped": [], "errors": [{"code": "INVALID_PATH", "reason": "core _lib not found (set GILBERTO_CORE_SKILLS)"}]}))
    sys.exit(1)

OUT = "projects/editorial/linkedin-engagement.json"
METRICS = ("impressions", "reactions", "comments", "shares", "clicks")
FIELDS = ("post_id", "date", *METRICS, "source")
ALIASES = {
    "post_id": ("post id", "post_id", "post url", "post link", "update id", "id"),
    "date": ("post publish date", "created date", "publish date", "date", "published at"),
    "impressions": ("impressions", "impressions (total)"),
    "reactions": ("reactions", "likes", "reactions (total)"),
    "comments": ("comments", "comments (total)"),
    "shares": ("shares", "reposts", "reposts (total)"),
    "clicks": ("clicks", "clicks (total)"),
}
_BY_ALIAS = {a: f for f, al in ALIASES.items() for a in al}
_DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y", "%d %b %Y", "%b %d, %Y")


def _date(v):
    v = str(v).strip()
    for s in (v, v.replace("T", " ").split(" ")[0]):
        for f in _DATE_FORMATS:
            try:
                return datetime.strptime(s, f).date().isoformat()
            except ValueError:
                pass


def _num(v, where, code):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, bool):
        raise MechanicError(code, detail=f"{where}: not a number: {v!r}")
    try:
        n = int(str(v).strip().replace(",", ""))
    except ValueError:
        raise MechanicError(code, detail=f"{where}: not a number: {v!r}")
    if n < 0:
        raise MechanicError(code, detail=f"{where}: negative: {v!r}")
    return n


def _row(raw, where, source, code):
    pid = str(raw.get("post_id") or "").strip()
    date = _date(raw.get("date") or "")
    if not pid or not date:
        raise MechanicError(code, detail=f"{where}: missing/invalid post id or date")
    return {"post_id": pid, "date": date, **{m: _num(raw.get(m), f"{where} {m}", code) for m in METRICS}, "source": source}


def parse_export(text):
    """LinkedIn CSV export -> (rows, unknown columns). Pure; tolerant header mapping."""
    text = text.lstrip("\ufeff")
    if not text.strip():
        return [], []
    reader = csv.reader(io.StringIO(text))
    header = next(reader)
    cols = [_BY_ALIAS.get(h.strip().lower()) for h in header]
    if "post_id" not in cols or "date" not in cols:
        raise MechanicError("MALFORMED_EXPORT", detail="no post id / date column")
    unknown = [h.strip() for h, c in zip(header, cols) if c is None and h.strip()]
    rows = []
    for i, rec in enumerate(reader, 2):
        if not any(c.strip() for c in rec):
            continue
        raw = {c: rec[j] for j, c in enumerate(cols) if c and j < len(rec)}
        rows.append(_row(raw, f"row {i}", "export", "MALFORMED_EXPORT"))
    return rows, unknown


def normalise_api(text):
    """connector-social payload `{"posts":[{post_id,date,...metrics}]}` -> rows (source api)."""
    try:
        posts = json.loads(text)["posts"]
        assert isinstance(posts, list) and all(isinstance(p, dict) for p in posts)
    except Exception:
        raise MechanicError("MALFORMED_API", detail='expected {"posts": [...]}')
    return [_row(p, f"post {i}", "api", "MALFORMED_API") for i, p in enumerate(posts, 1)]


def _ingest_file(root, rel, bad_code):
    base = os.path.realpath(os.path.join(root, "_ingest"))
    path = os.path.realpath(os.path.join(root, rel))
    if os.path.commonpath([base, path]) != base or not os.path.isfile(path):
        raise MechanicError("INVALID_PATH", detail=f"not a file inside _ingest/: {rel}")
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except UnicodeDecodeError:
        raise MechanicError(bad_code, detail=f"not UTF-8 text: {rel}")


def _existing(path):
    if not os.path.exists(path):
        return []
    try:
        with open(path, encoding="utf-8") as f:
            rows = json.load(f)["rows"]
        assert isinstance(rows, list)
        return rows
    except Exception:
        raise MechanicError("CORRUPT_OUTPUT", detail=OUT)


def _run(argv, env):
    p = ArgParser(prog="linkedin-ingest")
    p.add_argument("--export")
    p.add_argument("--api")
    a = p.parse_args(argv)
    root = env.get("GILBERTO_ROOT")
    if not root or not os.path.isdir(root):
        raise MechanicError("INVALID_PATH", detail="GILBERTO_ROOT unset")
    if not a.export and not a.api:
        raise MechanicError("INVALID_ARGS", detail="--export or --api required")
    extra = {}
    rows = None
    if a.api:
        try:
            text = _ingest_file(root, a.api, "MALFORMED_API")
        except MechanicError as e:
            if e.code != "INVALID_PATH" or not a.export:
                raise
            extra["apiUnavailable"] = True
        else:
            rows, extra["path"] = normalise_api(text), "api"
    if rows is None:
        rows, unknown = parse_export(_ingest_file(root, a.export, "MALFORMED_EXPORT"))
        extra["path"], extra["unknownColumns"] = "export", unknown
        if not rows:
            extra["notice"] = "empty export: 0 rows"
    merged = {(r["post_id"], r["date"]): r for r in _existing(os.path.join(root, OUT))}
    merged.update({(r["post_id"], r["date"]): r for r in rows})
    data = json.dumps({"schema": 1, "rows": [merged[k] for k in sorted(merged)]}, indent=2) + "\n"
    out = os.path.join(root, OUT)
    with Transaction() as tx:
        tx.mkdir(os.path.dirname(out))
        atomic_write(out, data)
    return [OUT], [], {**extra, "rows": len(rows)}


def main(argv, env):
    return result.run(_run, argv, env)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ))
