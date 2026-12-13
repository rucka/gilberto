#!/usr/bin/env python3
"""gilberto-capability-intelligence-distill: `scan` = the day's entities (summarize select d..d); `apply` = validate the agent's {claims, contradictions, todos} and append todos to journey/tasks.md."""
import datetime
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from _lib import result, tasks, vault_io  # noqa: E402
from _lib.result import MechanicError  # noqa: E402

SUMMARIZE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "gilberto-capability-intelligence-summarize", "script.py")
MAX_TODO = 200


def _parse(argv):
    p = result.ArgParser(prog="gilberto-capability-intelligence-distill", allow_abbrev=False)
    p.add_argument("command", choices=("scan", "apply"))
    p.add_argument("--date", default=datetime.date.today().isoformat())
    a = p.parse_args(argv)
    try:
        if len(a.date) != 10:
            raise ValueError
        datetime.date.fromisoformat(a.date)
    except ValueError:
        raise MechanicError("INVALID_ARGS", detail=f"{a.date!r} is not an ISO date YYYY-MM-DD")
    return a


def _scan(date, env):
    """-> (exit code, stdout, parsed JSON): sibling summarize for window date..date."""
    p = subprocess.run([sys.executable, SUMMARIZE, f"--since={date}", f"--until={date}"], env=dict(env), capture_output=True, text=True)
    try:
        return p.returncode, p.stdout, json.loads(p.stdout)
    except ValueError:
        raise MechanicError("SCAN_FAILED", exit=p.returncode)


def _str(v):
    return isinstance(v, str) and v.strip() != ""


def _links(v):
    return isinstance(v, list) and v and all(_str(x) for x in v)


def _validate(data, date):
    """-> data; raises INVALID_RESULT on wrong keys/types, date mismatch, multiline or >200-char todo."""
    bad = lambda reason: MechanicError("INVALID_RESULT", reason=reason)
    if not isinstance(data, dict) or set(data) != {"date", "claims", "contradictions", "todos"}:
        raise bad("keys must be exactly date, claims, contradictions, todos")
    if data["date"] != date:
        raise bad("date does not match --date")
    for k in ("claims", "contradictions", "todos"):
        if not isinstance(data[k], list) or not all(isinstance(i, dict) for i in data[k]):
            raise bad(f"{k} must be a list of objects")
    for i in data["claims"]:
        if set(i) != {"claim", "links"} or not _str(i["claim"]) or not _links(i["links"]):
            raise bad("claim must be {claim, links[≥1]}")
    for i in data["contradictions"]:
        if set(i) != {"a", "b", "links"} or not _str(i["a"]) or not _str(i["b"]) or not _links(i["links"]):
            raise bad("contradiction must be {a, b, links[≥1]}")
    for i in data["todos"]:
        if set(i) != {"todo", "link"} or not _str(i["todo"]) or not _str(i["link"]):
            raise bad("todo must be {todo, link}")
        if i["todo"].splitlines() != [i["todo"]] or len(i["todo"]) > MAX_TODO:
            raise bad(f"todo must be a single line ≤ {MAX_TODO} chars")
    return data


def _entities(scanned):
    return {e["link"]: e["entity"] for t in scanned["topics"] for s in t["sources"] for e in s["entities"]}


def _scan_cmd(date, env):
    code, out, _ = _scan(date, env)
    sys.stdout.write(out if out.endswith("\n") else out + "\n")
    return code


def _apply(date, env, stdin):
    try:
        data = _validate(json.loads(stdin), date)
    except ValueError:
        raise MechanicError("INVALID_RESULT", reason="stdin is not valid JSON")
    code, _, scanned = _scan(date, env)
    if code != 0 or scanned.get("status") != "ok":
        raise MechanicError("SCAN_FAILED", exit=code, errors=scanned.get("errors", []))
    known = _entities(scanned)
    used = [l for k in ("claims", "contradictions") for i in data[k] for l in i["links"]] + [i["link"] for i in data["todos"]]
    unknown = sorted({l for l in used if l not in known})
    if unknown:
        raise MechanicError("INVALID_LINK", links=unknown)
    root = vault_io.vault_root(env)
    written, skipped = [], []
    for i in data["todos"]:
        line = f"- [ ] {i['todo']} — [[{i['link']}|{known[i['link']]}]]"
        if tasks.append_task(root, line):
            written.append(line)
        else:
            skipped.append({"todo": line, "reason": "skipped (idempotent)"})
    return {"status": "ok", "date": date, **{k: data[k] for k in ("claims", "contradictions", "todos")}, "written": written, "skipped": skipped, "errors": []}


def main(argv=None, env=None, stdin=None):
    argv = sys.argv[1:] if argv is None else argv
    env = os.environ if env is None else env
    try:
        a = _parse(argv)
        if a.command == "scan":
            return _scan_cmd(a.date, env)
        out = _apply(a.date, env, sys.stdin.read() if stdin is None else stdin)
    except MechanicError as e:
        result.log(f"error: {e.code}")
        print(json.dumps({"status": "error", "date": None, "claims": [], "contradictions": [], "todos": [], "written": [], "skipped": [], "errors": [e.as_dict()]}))
        return 1
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
