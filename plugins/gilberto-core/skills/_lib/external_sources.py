"""External journal sources of REFLECT day: contributor `anatomy/playbooks/reflect/day/external-sources.md`.

Body grammar (one source per list item; no other prose is allowed outside headings/comments):
  - id: <slug>
    provider: <slug>
    profile: <slug>
    skill: <skill name>      # optional analysis skill
Pure helpers: parse/validate, id diff, default analysis, block validation/render, state file. No network, no vault note write.
"""
import datetime
import json
import os
import re
import zoneinfo

from . import integrations, playbook, vault_io
from .atomic_write import atomic_write
from .result import MechanicError

CONTRIBUTOR = "external-sources"
STATE = "anatomy/playbooks/reflect/day/external-sources/_state.json"
KEYS = ("id", "provider", "profile", "skill")
REQUIRED = ("id", "provider", "profile")
_SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
_ITEM = re.compile(r"^-[ \t]+([A-Za-z_][\w-]*):[ \t]*(.*?)[ \t]*$")
_KV = re.compile(r"^[ \t]+([A-Za-z_][\w-]*):[ \t]*(.*?)[ \t]*$")
_CMD_KEY = re.compile(r"(command|cmd|run|exec|script|shell|args)", re.I)
_CMD_VAL = re.compile(r"[\s;&|`$<>(){}\\]")
_SECRET_KEY = re.compile(r"(secret|token|passw|key|credential|bearer)", re.I)
_LABELS = ("happened", "decided", "open")
_OPEN = "<!-- gilberto:ext id=%s -->"
_CLOSE = "<!-- /gilberto:ext id=%s -->"
_SUB = re.compile(r"<!-- gilberto:ext id=([a-z0-9][a-z0-9-]*) -->\r?\n(.*?)\r?\n<!-- /gilberto:ext id=\1 -->", re.S)


def _bad(code, sid, reason, **x):
    return {"code": code, "source": sid, "reason": reason, **x}


def _classify(key, value):
    """-> reason | None. Never echoes the value."""
    if _CMD_KEY.fullmatch(key) or _CMD_VAL.search(value):
        return "executable-command"
    if key not in KEYS and _SECRET_KEY.search(key) or integrations._SECRET_PREFIX.match(value) or integrations._SECRET_BLOB.fullmatch(value):
        return "secret"
    if key not in KEYS:
        return "unknown-key"
    if not _SLUG.fullmatch(value):
        return "invalid-value"


def _blocks(body):
    """-> ([{fields, line}], errors) from the body list items."""
    cur, out, errors, comment = None, [], [], False
    for n, line in enumerate(body.splitlines(), 1):
        s = line.strip()
        if comment or s.startswith("<!--"):
            comment = "-->" not in s
            continue
        if not s or s.startswith("#"):
            continue
        m = _ITEM.match(line)
        if m:
            cur = {"fields": {}, "line": n, "bad": []}
            out.append(cur)
        else:
            m = _KV.match(line) if cur else None
        if not m:
            reason = "secret" if integrations._SECRET_PREFIX.search(s) else "executable-command" if _CMD_VAL.search(s) else "malformed"
            errors.append(_bad("INVALID_SOURCE", None, reason, line=n))
            continue
        k, v = m.group(1), m.group(2).strip("'\"")
        reason = _classify(k, v)
        if reason:
            cur["bad"].append(reason)
        elif k in cur["fields"]:
            cur["bad"].append("duplicate-key")
        else:
            cur["fields"][k] = v
    return out, errors


def _known(root, provider, profile):
    base = vault_io.resolve(root, "anatomy/integrations")
    if not (os.path.isdir(os.path.join(base, provider)) or os.path.isfile(os.path.join(base, provider + ".md"))):
        return "unknown-provider"
    if integrations.integration_path(root, provider, profile) is None:
        return "unknown-profile"


def load(root):
    """-> (valid sources [{id, provider, profile, skill}], typed per-source errors). Absent contributor -> ([], [])."""
    pb = playbook.resolve(root, "reflect", "day")
    part = next((p for p in (pb or {"parts": []})["parts"] if p["contributor"] == CONTRIBUTOR), None)
    if part is None:
        return [], []
    blocks, errors = _blocks(part["body"])
    ids = [b["fields"].get("id") for b in blocks if b["fields"].get("id")]
    sources = []
    for i, b in enumerate(blocks):
        f = b["fields"]
        sid = f.get("id") or f"#{i + 1}"
        reasons = list(b["bad"])
        reasons += [f"missing-{k}" for k in REQUIRED if k not in f] if not reasons else []
        if not reasons and ids.count(f["id"]) > 1:
            reasons.append("duplicate-id")
        if not reasons:
            reasons += [r for r in [_known(root, f["provider"], f["profile"])] if r]
        if reasons:
            errors += [_bad("INVALID_SOURCE", sid, r, line=b["line"]) for r in dict.fromkeys(reasons)]
        else:
            sources.append({"id": f["id"], "provider": f["provider"], "profile": f["profile"], "skill": f.get("skill")})
    return sources, errors


def zone(env):
    """Vault zone: IANA name in GILBERTO_TIMEZONE -> tzinfo, unset -> None (system local)."""
    name = env.get("GILBERTO_TIMEZONE")
    if not name:
        return None
    try:
        return zoneinfo.ZoneInfo(name)
    except (ValueError, OSError, KeyError):
        raise MechanicError("INVALID_TIMEZONE", detail="GILBERTO_TIMEZONE must be an IANA zone name")


def day_bounds(date, env):
    """Local calendar day [midnight, next midnight) of the vault zone -> two UTC instants.

    Zone: IANA name in GILBERTO_TIMEZONE, else the system local zone. DST days are 23/25 hours.
    """
    tz = zone(env)
    day = datetime.date.fromisoformat(date)

    def instant(d):
        local = datetime.datetime.combine(d, datetime.time.min)
        local = local.replace(tzinfo=tz) if tz else local.astimezone()
        return local.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    return instant(day), instant(day + datetime.timedelta(days=1))


def base_id(item_id):
    return item_id.rsplit("@", 1)[0]


def classify(items, prior_ids):
    """-> {item id: new|edited|unchanged}; the id embeds the provider revision, so an edit changes the id."""
    seen, bases = set(prior_ids), {base_id(i) for i in prior_ids}
    return {i["id"]: "unchanged" if i["id"] in seen else "edited" if base_id(i["id"]) in bases else "new" for i in items}


def _clean(text):
    """Drop comment markers until none is left (removal can splice a new one)."""
    while "<!--" in text or "-->" in text:
        text = text.replace("<!--", "").replace("-->", "")
    return text


_LINK_LINE = re.compile(r"\[[^\]]*\]\([^)]*\)")


def _title(item):
    lines = [l.strip() for l in item["markdown"].replace("\r\n", "\n").split("\n---\n", 1)[-1].splitlines() if l.strip() and l.strip() != "---"]
    text = [l for l in lines if not _LINK_LINE.fullmatch(l)]
    links = [re.match(r"\[([^\]]*)\]", l).group(1) for l in lines if _LINK_LINE.fullmatch(l)]
    title = text[0].lstrip("# ").strip() if text else (links[0] if links and links[0] else item["id"])
    if len(title) > 4 and title.startswith("**") and title.endswith("**"):
        title = title[2:-2].strip()
    return _clean(title)[:120]


def _link(item):
    return f"[{_title(item)}]({item['url']})" if item.get("url") else _title(item)


def default_analysis(items, status):
    """Deterministic happened/decided/open block, used only when the source declares no skill."""
    def lines(match):
        return [f"- {_link(i)}" for i in items if any(match(l) for l in i["markdown"].splitlines())] or ["- _none_"]

    happened = [f"- {_link(i)} ({status[i['id']]})" for i in items]
    decided = lines(lambda l: re.match(r"\s*(\*\*)?(decided|decision)\b", l, re.I))
    open_ = lines(lambda l: re.match(r"\s*[-*] \[ \]", l))
    return "\n".join(["**Happened**", *happened, "", "**Decided**", *decided, "", "**Open**", *open_])


def validate_block(block, items):
    """-> normalized block text; MechanicError('SKILL_OUTPUT_INVALID', reason) otherwise."""
    bad = lambda reason: MechanicError("SKILL_OUTPUT_INVALID", reason=reason)
    if not isinstance(block, str) or not block.strip():
        raise bad("block must be non-empty text")
    block = block.replace("\r\n", "\n").strip()
    if "<!--" in block or "-->" in block:
        raise bad("block must not contain HTML comments or markers")
    missing = [l for l in _LABELS if not re.search(rf"^\W*{l}\b", block, re.I | re.M)]
    if missing:
        raise bad("missing sections: " + ", ".join(missing))
    unlinked = [i["id"] for i in items if i.get("url") and i["url"] not in block]
    if unlinked:
        raise bad("block must link every original item")
    return block


def render(blocks, eol="\n"):
    """{id: block} -> outer managed block text, ids in sorted order."""
    from_ = "\n".join(f"{_OPEN % i}\n#### External: {i}\n\n{b}\n{_CLOSE % i}" for i, b in sorted(blocks.items()))
    return (f"<!-- gilberto:day-external -->\n{from_}\n<!-- /gilberto:day-external -->").replace("\n", eol)


def parse_blocks(outer):
    """outer managed block text -> {id: block body incl. heading}."""
    bodies = {m.group(1): m.group(2).replace("\r\n", "\n") for m in _SUB.finditer(outer)}
    return {k: v.split("\n\n", 1)[-1] for k, v in bodies.items()}


def load_state(root):
    try:
        with open(vault_io.resolve(root, STATE), encoding="utf-8") as f:
            state = json.load(f)
        if not isinstance(state, dict):
            raise ValueError
        return state
    except FileNotFoundError:
        return {}
    except ValueError:
        raise MechanicError("STATE_CORRUPT", file=STATE)


def save_state(root, state):
    path = vault_io.resolve(root, STATE)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    atomic_write(path, json.dumps(state, indent=2, sort_keys=True) + "\n")
