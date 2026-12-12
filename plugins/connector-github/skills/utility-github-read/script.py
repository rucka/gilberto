import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
try:
    from _lib import connector, frontmatter, result
    from _lib.connector import ConnectorError
except ImportError:
    print(json.dumps({"errors": [{"code": "provider", "reason": "set GILBERTO_CORE_SKILLS"}]}))
    sys.exit(1)

LINK = re.compile(
    r"https://github\.com/([a-zA-Z0-9]+(?:-[a-zA-Z0-9]+)*)/([a-zA-Z0-9_.-]+)/(issues|pull)/([1-9][0-9]*)"
)


def _gh(*args):
    try:
        return subprocess.run(["gh", *args], capture_output=True, encoding="utf-8", timeout=20)
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        raise ConnectorError("provider", reason="check gh installation and connectivity")


def _request(endpoint):
    response = _gh("api", "--hostname", "github.com", "--method", "GET", endpoint)
    if response.returncode:
        error = response.stderr.lower()
        if "http 429" in error or "rate limit" in error:
            raise ConnectorError("rate-limit", reason="wait for GitHub's rate limit to reset")
        if "http 404" in error:
            raise ConnectorError("not-found", reason="check the link and repository visibility")
        if "http 401" in error or "http 403" in error or "gh auth login" in error:
            raise ConnectorError("auth", reason="check gh auth status and repository access")
        raise ConnectorError("provider", reason="check GitHub availability and retry")
    try:
        return json.loads(response.stdout)
    except (ValueError, RecursionError):
        raise ConnectorError("provider", reason="invalid GitHub response, retry later")


def _literal(text):
    if re.search(r"[\ud800-\udfff]", text):
        raise ConnectorError("provider", reason="invalid GitHub text, retry later")
    longest = max(map(len, re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}\n{text}\n{fence}\n"


def _run(argv, env):
    parser = result.ArgParser(prog="utility-github-read", allow_abbrev=False)
    parser.add_argument("--url", required=True)
    parser.add_argument("--profile")
    try:
        args = parser.parse_args(argv)
    except result.MechanicError:
        raise ConnectorError("provider", reason="expected --url and --profile=default")
    if args.profile != "default":
        raise ConnectorError("profile-unresolved", reason="use default for the active gh account")
    match = LINK.fullmatch(args.url)
    if not match or match[2] in (".", ".."):
        raise ConnectorError("provider", reason="use a GitHub.com HTTPS issue or pull request URL")
    if _gh("auth", "status", "--active", "--hostname", "github.com", "--no-refresh").returncode:
        raise ConnectorError("auth", reason="sign in with gh auth login --hostname github.com")
    owner, repo, kind, number = match.groups()
    resource = "pulls" if kind == "pull" else "issues"
    item = connector.retry(lambda: _request(f"repos/{owner}/{repo}/{resource}/{number}"))
    if (not isinstance(item, dict)
            or str(item.get("number")) != number or not isinstance(item["number"], int)
            or not isinstance(item.get("title"), str)
            or "body" not in item or not isinstance(item["body"], (str, type(None)))
            or item.get("state") not in ("open", "closed")
            or (kind == "issues" and "pull_request" in item)
            or (kind == "pull" and not isinstance(item.get("merged"), bool))):
        raise ConnectorError("provider", reason="check item type and retry the GitHub request")
    label = "Pull request" if kind == "pull" else "Issue"
    state = "merged" if kind == "pull" and item["merged"] else item["state"]
    body = f"# [{label} {owner}/{repo} #{number}]({args.url})\n\n"
    body += _literal(item["title"])
    if item["body"]:
        body += "\n## Description\n\n" + _literal(item["body"])
    profile = f"github:{args.profile}"
    snapshot = frontmatter.dump({"state": state}, body)
    identity = json.dumps([args.url, profile, snapshot]).encode()
    return [{
        "id": hashlib.sha256(identity).hexdigest(),
        "markdown": connector.normalize_item(snapshot, args.url, profile),
    }]


if __name__ == "__main__":
    sys.exit(connector.run_utility(_run, sys.argv[1:], os.environ))
