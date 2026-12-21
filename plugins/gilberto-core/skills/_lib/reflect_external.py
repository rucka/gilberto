"""Offline external-reflection handoff. No network, credentials, or command dispatch."""
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import date as calendar_date
from urllib.parse import urlsplit

from . import diary_day, fetch_sources, frontmatter, integrations, vault_io
from .connector import CODES
from .result import MechanicError

CONFIG = "anatomy/playbooks/reflect/day/external-sources.md"
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
ITEM_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
REF = re.compile(r"(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-]+")
LIMIT = 512 * 1024
HEADINGS = {"happened": "What happened", "decided": "What was decided", "open": "Still open"}


def _mapping(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError
        out[key] = value
    return out


def _json(text):
    return json.loads(text, object_pairs_hook=_mapping)


def _read(path):
    with open(path, "rb") as f:
        data = f.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError
    return data.decode("utf-8")


def _slug(value):
    return isinstance(value, str) and SLUG.fullmatch(value) is not None


def load_config(root):
    """Read the exact vault contributor; JSON flow values, no shell or file paths."""
    try:
        try:
            raw = _read(vault_io.resolve(root, CONFIG))
        except FileNotFoundError:
            return []
        rows = re.match(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)", raw, re.S)
        if rows is None:
            raise ValueError
        pairs = [line.partition(":") for line in rows.group(1).splitlines() if line.strip()]
        options = _mapping((key, _json(value)) for key, sep, value in pairs if sep)
        required_options = {"event", "external_sources"}
        if (len(pairs) != len(options) or not required_options <= options.keys() <= required_options | {"journal_zone"}
                or options["event"] != "day"):
            raise ValueError
        journal_zone = options.get("journal_zone")
        if "journal_zone" in options:
            diary_day.zone(journal_zone)
        sources = options["external_sources"]
        if not isinstance(sources, list) or len(sources) > 24:
            raise ValueError
        ids, groups, result = set(), {}, []
        for source in sources:
            if not isinstance(source, dict):
                raise ValueError
            adapter = source.get("adapter")
            required = {"id", "adapter"} | ({"profile"} if adapter == "local-intake" else {"source"})
            if not required <= source.keys() <= required | {"analysis_skill", "group"}:
                raise ValueError
            key, profile = source["id"], source.get("profile")
            if adapter == "local-intake" and not _slug(profile):
                raise ValueError
            if adapter == "fetch-source":
                if journal_zone is None:
                    raise ValueError
                source = {**source, "journal_zone": journal_zone}
                selector = source["source"]
                if not isinstance(selector, dict) or selector.keys() != {"pillar", "contributor", "source_id"} or not all(map(_slug, selector.values())):
                    raise ValueError
            group, skill = source.get("group"), source.get("analysis_skill", "default")
            if not all(map(_slug, (key, skill))) or ("group" in source and not _slug(group)):
                raise ValueError
            if adapter not in ("local-intake", "fetch-source") or key in ids or source.get("analysis_skill") == "default":
                raise ValueError
            if group and "analysis_skill" in source and groups.setdefault(group, skill) != skill:
                raise ValueError
            ids.add(key)
            result.append(source)
        return [{**s, "analysis_skill": s.get("analysis_skill", groups.get(s.get("group"), "default"))} for s in result]
    except (OSError, ValueError, RecursionError, MechanicError):
        raise MechanicError("INVALID_EXTERNAL_CONFIG", file=CONFIG, detail="use event day and a JSON external_sources list with unique IDs, local-intake with profile or fetch-source with exact declaration and IANA journal_zone, plus optional analysis skill/group")


def _skill_status(env, name):
    if name == "default":
        return None
    base = os.path.realpath(env.get("GILBERTO_SKILLS_DIR") or os.path.join(env.get("HOME", os.path.expanduser("~")), ".claude", "plugins"))
    path = os.path.join(glob.escape(base), "**", "skills", name, "SKILL.md")
    found = False
    for candidate in sorted(glob.glob(path, recursive=True)):
        if not os.path.realpath(candidate).startswith(base + os.sep) or not os.path.isfile(candidate):
            continue
        found = True
        try:
            metadata, _ = frontmatter.parse(_read(candidate).replace("\r\n", "\n"))
        except (OSError, ValueError):
            continue
        if metadata.get("name") == name and metadata.get("external_reflection_analysis") is True:
            return None
    return "ANALYSIS_SKILL_INVALID" if found else "ANALYSIS_SKILL_MISSING"


def _url(value):
    # Canonical HTTPS only: no userinfo, query tokens or Markdown delimiters.
    if not isinstance(value, str) or len(value) > 2048 or re.search(r'[\s\x00-\x1f\x7f<>\\()[\]]', value):
        return False
    try:
        url = urlsplit(value)
        return bool(url.scheme == "https" and url.hostname and url.username is None and url.password is None and "?" not in value and url.port in (None, 443))
    except ValueError:
        return False


def _items_path(root, date, key):
    rel = f"journal/external-inbox/{date}/{key}.json"
    path = vault_io.resolve(root, rel)
    if path != os.path.join(root, rel) or not os.path.isfile(path) and os.path.exists(path):
        raise ValueError
    return rel, path


def _validate_items(payload):
    if not isinstance(payload, list) or len(payload) > 64:
        raise ValueError
    items = {}
    required = {"id", "revision", "url", "text"}
    for row in payload:
        if not isinstance(row, dict) or not required <= row.keys() <= required | {"vault_ref"}:
            raise ValueError
        if not all(isinstance(row[k], str) for k in row):
            raise ValueError
        if not ITEM_ID.fullmatch(row["id"]) or not ITEM_ID.fullmatch(row["revision"]) or not _url(row["url"]):
            raise ValueError
        if not row["text"].strip() or len(row["text"]) > 4096 or row["id"] in items:
            raise ValueError
        if "vault_ref" in row and not REF.fullmatch(row["vault_ref"]):
            raise ValueError
        items[row["id"]] = row
    return [items[k] for k in sorted(items)]


def _bind(root, source):
    entry = fetch_sources.exact_source(root, source["source"])
    if entry.get("provider") != "slack":
        raise MechanicError("EXTERNAL_PROVIDER_UNSUPPORTED")
    try:
        profile = entry.get("profile") or fetch_sources.resolve_profile(root, entry)
        # Fetch routes reference-scoped data to an isolated layout; the daily note is global.
        if integrations.resolve_scope(root, "slack", profile):
            raise MechanicError("EXTERNAL_SOURCE_SCOPE")
    except MechanicError as e:
        raise MechanicError(e.code) from None
    except (OSError, ValueError, RecursionError):
        raise MechanicError("INVALID_EXTERNAL_SOURCE") from None
    origin = hashlib.sha256(json.dumps([source["source"], entry["url"], profile], sort_keys=True).encode()).hexdigest()
    return entry["url"], profile, origin


def _items(root, date, source):
    origin, window = None, None
    if source["adapter"] == "fetch-source":
        try:
            window = diary_day.metadata(calendar_date.fromisoformat(date), source["journal_zone"])
        except ValueError:
            return None, "INVALID_JOURNAL_WINDOW"
        try:
            _, profile, origin = _bind(root, source)
        except MechanicError as e:
            return None, e.code
        except (OSError, ValueError, RecursionError):
            return None, "INVALID_EXTERNAL_SOURCE"
    else:
        profile = source["profile"]
    try:
        _, path = _items_path(root, date, source["id"])
        payload = _json(_read(path))
        fields = {"profile", "items"} | ({"origin", "window"} if origin is not None else set())
        if not isinstance(payload, dict) or payload.keys() != fields or payload["profile"] != profile or payload.get("origin") != origin or payload.get("window") != window:
            raise ValueError
        return _validate_items(payload["items"]), None
    except FileNotFoundError:
        return None, "EXTERNAL_INPUT_MISSING"
    except (OSError, ValueError, RecursionError, MechanicError):
        return None, "INVALID_EXTERNAL_INPUT"


def collect(root, date, env, source):
    """Explicit, one-source offline-intake bridge. No Fetch writes, fallback or cursor."""
    zone = source["journal_zone"]
    try:
        window = diary_day.metadata(calendar_date.fromisoformat(date), zone)
    except ValueError:
        raise MechanicError("INVALID_JOURNAL_WINDOW") from None
    url, profile, origin = _bind(root, source)
    reader = fetch_sources.registered_slack_reader(root, env)
    argv = [sys.executable, reader, f"--url={url}", f"--profile={profile}", f"--journal-date={date}", f"--journal-zone={zone}"]
    bad = lambda **x: MechanicError("EXTERNAL_COLLECT_FAILED", **x)
    try:
        rel, path = _items_path(root, date, source["id"])
        raw = subprocess.run(argv, env={**os.environ, **env, "GILBERTO_ROOT": root,
                                        "GILBERTO_CORE_SKILLS": fetch_sources.SKILLS},
                             capture_output=True, timeout=120)
        if len(raw.stdout) > LIMIT:
            raise ValueError
        out = _json(raw.stdout)
        if raw.returncode:
            code = out["errors"][0]["code"]
            raise bad(utility_code=code if code in CODES else "provider")
        if not isinstance(out, dict) or out.keys() != {"items"}:
            raise ValueError
        items = _validate_items(out["items"])
        if any(set(row) != {"id", "revision", "url", "text"} for row in items):
            raise ValueError
        encoded = json.dumps({"profile": profile, "origin": origin, "window": window, "items": items},
                             sort_keys=True, ensure_ascii=False) + "\n"
        if len(encoded.encode("utf-8")) > LIMIT:
            raise ValueError
        try:
            if _read(path) == encoded:
                return [], ["skipped (idempotent)"]
        except FileNotFoundError:
            pass
        folder = os.path.dirname(path)
        os.makedirs(folder, mode=0o700, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=folder, delete=False) as f:
            tmp = f.name
            try:
                f.write(encoded)
                f.flush()
                os.fsync(f.fileno())
                os.replace(tmp, path)
            finally:
                if os.path.isfile(tmp):
                    os.unlink(tmp)
        return [rel], []
    except (OSError, ValueError, IndexError, KeyError, TypeError, RecursionError, subprocess.TimeoutExpired):
        raise bad(utility_code="provider") from None


def markers(key):
    return f"<!-- gilberto:external-reflection {key} -->", f"<!-- /gilberto:external-reflection {key} -->"


def prepare(root, date, env, sources, text, span):
    results = []
    for source in sources:
        key, skill = source["id"], source["analysis_skill"]
        skill_error = _skill_status(env, skill)
        if skill_error:
            results.append({"id": key, "status": skill_error})
            continue
        start, end = markers(key)
        bounds = span(text, start, end, f"external-reflection {key}")
        items, error = _items(root, date, source)
        if not items:
            results.append({"id": key, "status": error or "EXTERNAL_INPUT_EMPTY"})
            continue
        fingerprint = hashlib.sha256(json.dumps([source, items], sort_keys=True).encode()).hexdigest()
        state = f"<!-- gilberto:external-reflection-state {fingerprint} -->"
        if bounds and state in text[bounds[0]:bounds[1]]:
            results.append({"id": key, "status": "unchanged"})
        else:
            results.append({**source, "status": "ready", "fingerprint": fingerprint, "items": items})
    return results


def load_analysis(path, sources):
    if path is None:
        return {}
    try:
        output = _json(_read(path))
        if not isinstance(output, dict) or not output.keys() <= {s["id"] for s in sources}:
            raise ValueError
        return output
    except (OSError, ValueError, RecursionError):
        raise MechanicError("INVALID_EXTERNAL_ANALYSIS", detail="supply a JSON object keyed by configured source ID")


def _literal(s):
    # Plain, single-line analyst text; only the renderer may add markup or links.
    return re.sub(r"([\\`*_{}\[\]<>#!~|])", r"\\\1", " ".join(s.split()))


def render(entry, output):
    if output is None:
        return None, "EXTERNAL_ANALYSIS_REQUIRED"
    if not isinstance(output, dict) or output.keys() != {"fingerprint", *HEADINGS}:
        return None, "INVALID_EXTERNAL_ANALYSIS"
    if output["fingerprint"] != entry["fingerprint"]:
        return None, "EXTERNAL_ANALYSIS_STALE"
    items = {x["id"]: x for x in entry["items"]}
    start, end = markers(entry["id"])
    lines = [start, f"### External: {entry['id']}"]
    for field, heading in HEADINGS.items():
        lines.append(f"#### {heading}")
        facts = output[field]
        if not isinstance(facts, list) or len(facts) > 20:
            return None, "INVALID_EXTERNAL_ANALYSIS"
        if not facts:
            lines.append("_None identified._")
        for fact in facts:
            if not isinstance(fact, dict) or fact.keys() != {"text", "item_ids"}:
                return None, "INVALID_EXTERNAL_ANALYSIS"
            text, ids = fact["text"], fact["item_ids"]
            if not isinstance(text, str) or not text.strip() or len(text) > 700 or not isinstance(ids, list) or not 1 <= len(ids) <= 8:
                return None, "INVALID_EXTERNAL_ANALYSIS"
            if any(not isinstance(k, str) or k not in items for k in ids):
                return None, "INVALID_EXTERNAL_ANALYSIS"
            links = []
            for key in dict.fromkeys(ids):
                item = items[key]
                links.append(f"[Original]({item['url']})")
                if "vault_ref" in item:
                    links.append(f"[[{item['vault_ref']}|Vault reference]]")
            lines.append(f"- {_literal(text)} ({', '.join(links)})")
    lines += [f"<!-- gilberto:external-reflection-state {entry['fingerprint']} -->", end]
    return "\n".join(lines), None
