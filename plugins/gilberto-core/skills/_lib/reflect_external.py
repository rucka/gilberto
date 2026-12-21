"""Offline external-reflection handoff. No network, credentials, or command dispatch."""
import glob
import hashlib
import json
import os
import re
from urllib.parse import urlsplit

from . import frontmatter, vault_io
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
        if len(pairs) != len(options) or set(options) != {"event", "external_sources"} or options["event"] != "day":
            raise ValueError
        sources = options["external_sources"]
        if not isinstance(sources, list) or len(sources) > 24:
            raise ValueError
        ids, groups, result = set(), {}, []
        for source in sources:
            required = {"id", "adapter", "profile"}
            if not isinstance(source, dict) or not required <= source.keys() <= required | {"analysis_skill", "group"}:
                raise ValueError
            key, profile = source["id"], source["profile"]
            group, skill = source.get("group"), source.get("analysis_skill", "default")
            if not all(map(_slug, (key, profile, skill))) or ("group" in source and not _slug(group)):
                raise ValueError
            if source["adapter"] != "local-intake" or key in ids or source.get("analysis_skill") == "default":
                raise ValueError
            if group and "analysis_skill" in source and groups.setdefault(group, skill) != skill:
                raise ValueError
            ids.add(key)
            result.append(source)
        return [{**s, "analysis_skill": s.get("analysis_skill", groups.get(s.get("group"), "default"))} for s in result]
    except (OSError, ValueError, RecursionError, MechanicError):
        raise MechanicError("INVALID_EXTERNAL_CONFIG", file=CONFIG, detail="use event day and a JSON external_sources list with unique IDs, local-intake adapter, profile and optional analysis skill/group")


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


def _items(root, date, key, profile):
    rel = f"journal/external-inbox/{date}/{key}.json"
    try:
        path = vault_io.resolve(root, rel)
        if path != os.path.join(root, rel) or not os.path.isfile(path) and os.path.exists(path):
            raise ValueError
        payload = _json(_read(path))
        if not isinstance(payload, dict) or payload.keys() != {"profile", "items"} or payload["profile"] != profile or not isinstance(payload["items"], list) or len(payload["items"]) > 64:
            raise ValueError
        items = {}
        required = {"id", "revision", "url", "text"}
        for row in payload["items"]:
            if not isinstance(row, dict) or not required <= row.keys() <= required | {"vault_ref"}:
                raise ValueError
            if not all(isinstance(row[k], str) for k in row):
                raise ValueError
            if not ITEM_ID.fullmatch(row["id"]) or not ITEM_ID.fullmatch(row["revision"]) or not _url(row["url"]):
                raise ValueError
            if not (0 < len(row["text"].strip())) or len(row["text"]) > 4096 or row["id"] in items:
                raise ValueError
            if "vault_ref" in row and not REF.fullmatch(row["vault_ref"]):
                raise ValueError
            items[row["id"]] = row
        return [items[k] for k in sorted(items)], None
    except FileNotFoundError:
        return None, "EXTERNAL_INPUT_MISSING"
    except (OSError, ValueError, RecursionError, MechanicError):
        return None, "INVALID_EXTERNAL_INPUT"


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
        items, error = _items(root, date, key, source["profile"])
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
