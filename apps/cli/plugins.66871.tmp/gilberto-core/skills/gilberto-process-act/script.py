import datetime
import json
import os
import re
import subprocess
import sys
import time

SKILLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, SKILLS)

from _lib import connector, integrations, result, tasks, vault_io  # noqa: E402
from _lib.atomic_write import Transaction  # noqa: E402
from _lib.connector import ConnectorError  # noqa: E402
from _lib.result import MechanicError  # noqa: E402

LINK_DAY = "gilberto-capability-journey-daily-link-day"
START, END = "<!-- gilberto:actions -->", "<!-- /gilberto:actions -->"
ID, KEY = re.compile(r"[\w.-]{1,64}"), re.compile(r"[a-z][a-z0-9-]*")
UTILITY = re.compile(r"(utility|connector)-[a-z0-9-]+")
SECRET = re.compile(r"secret|token|pass|credential|auth|key", re.I)
ID_MARK = re.compile(r"<!-- id:([\w.-]+) -->")
TIMEOUT = 300
_sleep = time.sleep  # own handle: tests stub this, not the global time module (subprocess polls it)
SLACK, SLACK_MAX, PREVIEW = "utility-slack-send", 40000, 200
REF = re.compile(r"[^\w.:/#?=&%~+-]")
GMAIL, GMAIL_MAX = "utility-gmail-write", 100000
RETRY = (SLACK, GMAIL)
CTRL = re.compile(r"[\x00-\x1f\x7f]")
RULE_SECTIONS = {"## Soglie": "soglie", "## Thresholds": "thresholds", "## Silence": "silence"}
SELECTOR = re.compile(r"((?:utility|connector)-[a-z0-9-]+)(?:/([A-Za-z0-9][\w.-]{0,79}))?")


def _bad(reason):
    return MechanicError("INVALID_INTENTION", reason=reason)


def _intention(raw):
    try:
        i = json.loads(raw)
    except (TypeError, ValueError):
        raise _bad("not JSON")
    if not isinstance(i, dict):
        raise _bad("not an object")
    if not isinstance(i.get("id"), str) or not ID.fullmatch(i["id"]):
        raise _bad("id")
    a = i.get("action")
    if not isinstance(a, str) or not 0 < len(a) <= 80 or re.search(r"[\x00-\x1f\x7f]|<!--|-->", a):
        raise _bad("action")
    if not isinstance(i.get("utility"), str) or not UTILITY.fullmatch(i["utility"]):
        raise _bad("utility")
    p = i.get("params")
    if not isinstance(p, dict) or not all(KEY.fullmatch(k) and isinstance(v, (str, int, float, bool)) for k, v in p.items()):
        raise _bad("params")
    if i["utility"] == SLACK:
        for k in ("channel", "text"):
            if not isinstance(p.get(k), str) or not p[k].strip():
                raise _bad(k)
        if len(p["text"]) > SLACK_MAX:
            raise _bad("text too long")
        if "thread" in p and (not isinstance(p["thread"], str) or not p["thread"]):
            raise _bad("thread")
    if i["utility"] == GMAIL:
        if a != "draft":
            raise _bad("action")
        if set(p) - {"to", "subject", "body", "cc", "bcc", "profile"}:
            raise _bad("params")
        for k in ("to", "subject", "cc", "bcc"):
            v = p.get(k)
            if k in p and (not isinstance(v, str) or CTRL.search(v) or (k != "subject" and (not v.strip() or "@" not in v))):
                raise _bad(k)
        if "to" not in p or "subject" not in p:
            raise _bad("to" if "to" not in p else "subject")
        if not isinstance(p.get("body"), str) or not p["body"].strip() or len(p["body"]) > GMAIL_MAX:
            raise _bad("body")
    return i


def _policy(root):
    """-> [(utility, action|None, source)] from preferences.md `## Soglie|Thresholds` (`act-auto-confirm: <sel>`) and `## Silence` (`act:<sel>`),
    in file order. Unreadable file or invalid rule -> ignored, logged (fail closed: confirmation stays required)."""
    try:
        with open(vault_io.resolve(root, "anatomy/preferences.md"), encoding="utf-8") as f:
            lines = f.read().splitlines()
    except (OSError, UnicodeDecodeError, MechanicError) as e:
        result.log(f"anatomy/preferences.md unreadable ({type(e).__name__}); no act auto-confirm rules")
        return []
    rules, src = [], None
    for line in lines:
        if line.startswith("## "):
            src = RULE_SECTIONS.get(line.strip())
            continue
        s = re.sub(r"^[-*][ \t]+", "", line.strip())
        m = re.fullmatch(r"`([^`]*)`(?:[ \t].*)?", s)
        s = (m.group(1) if m else s).strip()
        key = "act:" if src == "silence" else "act-auto-confirm:"
        if not src or not s.startswith(key):
            continue
        sel = s[len(key) :].strip()
        m = SELECTOR.fullmatch(sel)
        if m:
            rules.append((m.group(1), m.group(2), src))
        else:
            result.log(f"invalid act rule in {src} ignored: {sel!r}")
    return rules


def _rule(env, i):
    """-> (source, "<source>: <utility>[/<action>]") of the first rule matching exactly, else None."""
    try:
        root = vault_io.vault_root(env)
    except MechanicError:
        result.log("vault unresolved; no act auto-confirm rules")
        return None
    for u, a, src in _policy(root):
        if u == i["utility"] and a in (None, i["action"]):
            return src, f"{src}: {u}" + (f"/{a}" if a else "")
    return None


def _utility(env, name):
    path = os.path.join(env.get("GILBERTO_SKILLS_DIR") or SKILLS, name, "script.py")
    if not os.path.isfile(path):
        raise MechanicError("UTILITY_NOT_FOUND", utility=name)
    return path


def _plan(i):
    params = {k: "***" if SECRET.search(k) else v for k, v in i["params"].items()}
    effect = f"dispatch to {i['utility']}: {i['action']}"
    if i["utility"] == SLACK:
        t = params["text"]
        params["text"] = t[:PREVIEW] + "…" if len(t) > PREVIEW else t
        effect = "posts to Slack"
    elif i["utility"] == GMAIL:
        t = params["body"]
        params["body"] = t[:PREVIEW] + "…" if len(t) > PREVIEW else t
        effect = "creates Gmail draft (not sent)"
    return {"id": i["id"], "action": i["action"], "utility": i["utility"], "params": params, "effect": effect}


def _args(params):
    out = []
    for k, v in params.items():
        if v is True:
            out.append(f"--{k}")
        elif v is not False:
            out.append(f"--{k}={v}")
    return out


def _clean(code):
    return re.sub(r"[^\w.-]", "", str(code))[:40] or "error"


def _execute(env, i):
    """-> (status, result, error code)."""
    if i["utility"] not in RETRY:
        return _once(env, i)

    def attempt():
        r = _once(env, i)
        if r[2] == "rate-limit":
            raise ConnectorError("rate-limit")
        return r

    try:
        return connector.retry(attempt, sleep=lambda s: _sleep(s))
    except ConnectorError:
        return "failed", None, "rate-limit"


def _once(env, i):
    script = _utility(env, i["utility"])
    try:
        r = subprocess.run([sys.executable, script, *_args(i["params"])], capture_output=True, text=True, env={**os.environ, **env}, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return "failed", None, "timeout"
    try:
        out = json.loads(r.stdout)
        if not isinstance(out, dict):
            raise ValueError
    except ValueError:
        return "failed", None, f"exit-{r.returncode}" if r.returncode else "bad-output"
    errs = out.get("errors")
    if r.returncode or errs:
        code = errs[0].get("code") if errs and isinstance(errs[0], dict) else None
        return "failed", out, _clean(code) if code else f"exit-{r.returncode}"
    return "executed", out, None


def _ref(i, out):
    if i["utility"] not in RETRY or not out:
        return ""
    items = out.get("items")
    it = items[0] if isinstance(items, list) and items and isinstance(items[0], dict) else {}
    raw = it.get("id") if i["utility"] == GMAIL else it.get("permalink") or it.get("ts")
    ref = REF.sub("", str(raw or ""))[:200]
    return f" — ref: {ref}" if ref else ""


def _link_day(env, date):
    script = os.path.join(SKILLS, LINK_DAY, "script.py")
    if not os.path.isfile(script):
        raise MechanicError("STEP_MISSING", step=LINK_DAY)
    try:
        r = subprocess.run([sys.executable, script, f"--date={date}"], capture_output=True, text=True, env={**os.environ, **env}, timeout=120)
        out = json.loads(r.stdout)
    except (subprocess.TimeoutExpired, ValueError):
        raise MechanicError("WRITE_FAILED", step=LINK_DAY)
    if r.returncode != 0 or out.get("status") not in ("ok", "skipped"):
        errs = out.get("errors") or [{}]
        raise MechanicError(errs[0].get("code", "WRITE_FAILED"), step=LINK_DAY)


def _block(text, rel):
    """-> (start, end) of the managed block or None."""
    if text.count(START) != 1 or text.count(END) != 1 or text.index(START) > text.index(END):
        if text.count(START) or text.count(END):
            raise MechanicError("INVALID_INDEX", path=rel)
        return None
    return text.index(START), text.index(END)


def _traced(root, iid):
    for d, _, files in os.walk(os.path.join(root, "journey")):
        for n in files:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}\.md", n):
                continue
            try:
                with open(os.path.join(d, n), "rb") as f:
                    t = f.read().decode("utf-8", "replace")
            except OSError:
                continue
            try:
                span = _block(t, n)
            except MechanicError:
                span = (0, len(t))
            if span and iid in ID_MARK.findall(t[span[0] : span[1]]):
                return True
    return False


def _add(text, span, line):
    eol = "\r\n" if "\r\n" in text else "\n"
    if span:
        at = span[1]
        return text[:at] + line + eol + text[at:]
    blk = f"{START}{eol}{line}{eol}{END}"
    h = re.search(r"^## Actions[ \t]*\r?$", text, re.M)
    if h:
        nxt = re.compile(r"^## ", re.M).search(text, h.end())
        at = nxt.start() if nxt else len(text)
        head, tail = text[:at], text[at:]
        sep = "" if re.search(r"\n\r?\n\Z", head) else (eol if head.endswith("\n") else eol * 2)
        return f"{head}{sep}{blk}{eol}" + (eol + tail if tail else "")
    sep = ("" if text.endswith("\n") else eol) + eol
    return f"{text}{sep}## Actions{eol}{eol}{blk}{eol}"


def _run(argv, env):
    p = result.ArgParser(prog="gilberto-process-act")
    p.add_argument("cmd", choices=["plan", "run"])
    p.add_argument("--intention")
    p.add_argument("--confirmed")
    a = p.parse_args(argv)
    if a.intention is None:
        raise MechanicError("INVALID_ARGS", detail="--intention required")
    i = _intention(a.intention)
    _utility(env, i["utility"])
    auto = _rule(env, i) if a.cmd == "plan" or a.confirmed is None else None
    if a.cmd == "plan":
        return [], [], {"status": "planned", "plan": {**_plan(i), "confirmation": "auto" if auto else "required", **({"rule": auto[1]} if auto else {})}}
    if a.confirmed is None and not auto:
        raise MechanicError("CONFIRMATION_REQUIRED")

    root = vault_io.vault_root(env)
    if i["utility"] in RETRY and integrations.is_unattended(env) and not _traced(root, i["id"]):
        p = i["params"]
        if i["utility"] == SLACK:
            prov, op, summary = "slack", "send", f"{p['channel']} {p['text'][:PREVIEW]}"
        else:
            prov, op, summary = "gmail", "write", f"{p['to']} {p['subject']}"[:PREVIEW]
        integrations.guard_write(root, prov, p.get("profile") or "default", op, i["action"], True, summary=summary)
        return [tasks.TASKS], [], {"status": "pending"}
    now = datetime.datetime.fromisoformat(env["GILBERTO_NOW"]) if env.get("GILBERTO_NOW") else datetime.datetime.now()
    day = now.date().isoformat()
    _link_day(env, day)
    rel = f"journey/{day[:4]}/{day[5:7]}/{day}.md"
    if _traced(root, i["id"]):
        result.log("skipped (idempotent)")
        return [], [rel], {}
    path = vault_io.resolve(root, rel)
    try:
        with open(path, encoding="utf-8", newline="") as f:
            text = f.read()
    except UnicodeDecodeError:
        raise MechanicError("INVALID_ENCODING", path=rel)
    span = _block(text, rel)

    if auto or a.confirmed == "yes":
        status, out, err = _execute(env, i)
    else:
        status, out, err = "declined", None, None
    line = f"- {now:%H:%M} {i['action']} — {status} — {i['utility']}" + (f" — error: {err}" if err else "") + _ref(i, out) + (f" — auto: {auto[0]}" if auto else "") + f" <!-- id:{i['id']} -->"
    try:
        with Transaction() as t:
            t.write(path, _add(text, span, line))
    except OSError as e:
        result.log(f"trace write failed ({e}); action status: {status}")
        raise MechanicError("TRACE_WRITE_FAILED", error=str(e), status=status, result=out)
    if status == "failed":
        raise MechanicError("UTILITY_FAILED", error=err, trace=rel, result=out)
    return [rel], [], {"status": "ok" if status == "executed" else status, **({"result": out} if out is not None else {})}


def main(argv=None, env=None):
    return result.run(_run, sys.argv[1:] if argv is None else argv, os.environ if env is None else env)


if __name__ == "__main__":
    sys.exit(main())
