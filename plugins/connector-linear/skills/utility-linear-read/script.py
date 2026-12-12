import http.client
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from uuid import UUID

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
try:
    from _lib import connector, integrations, result, secrets, vault_io
    from _lib.connector import ConnectorError
except ImportError:
    print(json.dumps({"errors": [{"code": "provider", "reason": "set GILBERTO_CORE_SKILLS"}]}))
    sys.exit(1)

ACCESS = "query Access($id: String!) { organization { id } project(id: $id) { id url } }"
ISSUES = """
query Issues($id: String!, $after: String) {
  project(id: $id) {
    id
    issues(first: 50, after: $after, includeArchived: true) {
      nodes { id title state { name } url project { id } updatedAt }
      pageInfo { hasNextPage endCursor }
    }
  }
}
"""


def _binding(values, kind):
    if isinstance(values, list) and len(values) == 1 and isinstance(values[0], str):
        prefix, _, value = values[0].partition(":")
        try:
            if prefix == kind and str(UUID(value)) == value:
                return value
        except ValueError:
            pass
    raise ConnectorError("auth", reason=f"configure one {kind}:<uuid> binding")


def _profile(env, name):
    try:
        path = integrations.integration_path(vault_io.vault_root(env), "linear", name) if name else None
    except result.MechanicError:
        path = None
    if not path:
        raise ConnectorError("profile-unresolved", reason="select a configured Linear profile")
    try:
        config = integrations.validate_integration(path)
    except result.MechanicError:
        raise ConnectorError("auth", reason="check the Linear integration file")
    if (config.get("provider") != "linear" or config.get("profile") != name
            or config.get("secret") != f"keychain:gilberto/linear/{name}"):
        raise ConnectorError("auth", reason="check Linear provider, profile and keychain reference")
    workspace = _binding(config.get("accounts"), "workspace")
    project = _binding(config.get("channels"), "project")
    try:
        token = secrets.resolve(config["secret"])
    except (ConnectorError, OSError, ValueError):
        token = None
    if not isinstance(token, str) or not token or not token.isascii() or not token.isprintable():
        raise ConnectorError("auth", reason="configure a Linear API key for this profile")
    return workspace, project, token


def _request(token, query, variables, timeout):
    connection = http.client.HTTPSConnection("api.linear.app", timeout=timeout)
    try:
        connection.request("POST", "/graphql", json.dumps({"query": query, "variables": variables}),
                           {"Authorization": token, "Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status in (401, 403):
            raise ConnectorError("auth", reason="check Linear API key and permissions")
        if response.status == 429:
            delay = response.getheader("Retry-After", "").strip()
            seconds = int(delay) if re.fullmatch(r"[0-9]{1,6}", delay) else 0
            raise ConnectorError("rate-limit", reason="retry Linear later", retry_after=seconds)
        if 500 <= response.status < 600:
            raise OSError
        if response.status not in (200, 400):
            raise ConnectorError("provider", reason="Linear request failed")
        payload = json.loads(response.read())
    except (ValueError, RecursionError):
        raise ConnectorError("provider", reason="check Linear availability and retry")
    finally:
        connection.close()
    if isinstance(payload, dict) and payload.get("errors"):
        for error in payload["errors"] if isinstance(payload["errors"], list) else ():
            details = error.get("extensions") if isinstance(error, dict) else None
            if isinstance(details, dict) and details.get("code") in ("FORBIDDEN", "UNAUTHENTICATED"):
                raise ConnectorError("auth", reason="check Linear API key and permissions")
            if isinstance(details, dict) and details.get("code") == "RATELIMITED":
                raise ConnectorError("rate-limit", reason="retry Linear later")
        raise ConnectorError("provider", reason="Linear query failed")
    if response.status != 200 or not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
        raise ConnectorError("provider", reason="invalid Linear response")
    return payload["data"]


def _query(token, query, variables, deadline):
    for attempt in range(3):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ConnectorError("provider", reason="Linear read timed out")
        try:
            return _request(token, query, variables, min(10, remaining))
        except ConnectorError as error:
            if error.code != "rate-limit":
                raise
            failure = error
        except (OSError, http.client.HTTPException):
            failure = ConnectorError("provider", reason="check Linear availability and retry")
        delay = max(0.5 * 2**attempt, failure.extra.get("retry_after", 0))
        if attempt == 2 or time.monotonic() + delay >= deadline:
            raise failure
        time.sleep(delay)


def _literal(text):
    return re.sub(r"([\\`*_{}\[\]()<>#!|~&$])", r"\\\1", " ".join(text.split()))


def _note(node, profile, issue_url, token):
    uid, revision, url = node["id"], node["updatedAt"], node["url"]
    title, state = node["title"], node["state"]["name"]
    invalid = ConnectorError("provider", reason="invalid Linear issue")
    if any(token in value for value in (uid, revision, url, title, state)):
        raise invalid
    if not issue_url.fullmatch(url) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?Z", revision
    ):
        raise invalid
    try:
        if str(UUID(uid)) != uid:
            raise invalid
        created = datetime.fromisoformat(revision).date().isoformat()
        body = f"# {_literal(title)}\n\nState: {_literal(state)}\n\n<{url}>\n"
        body.encode("utf-8")
    except ValueError:
        raise invalid
    return {
        "id": f"{profile}:{node['project']['id']}:{uid}:{revision}",
        "markdown": connector.normalize_item(body, url, profile, created=created),
    }


def _issues(token, project, deadline, profile, issue_url):
    issues = {}
    cursors = set()
    cursor = None
    invalid = ConnectorError("provider", reason="incomplete Linear issue page")
    while True:
        data = _query(token, ISSUES, {"id": project, "after": cursor}, deadline)
        match data.get("project"):
            case {"id": target, "issues": {"nodes": list(nodes), "pageInfo": {
                "hasNextPage": bool(more), "endCursor": cursor,
            }}} if target == project:
                pass
            case _:
                raise invalid
        for node in nodes:
            if not isinstance(node, dict) or not isinstance(node.get("project"), dict):
                raise invalid
            owner = node["project"].get("id")
            if not isinstance(owner, str) or not owner:
                raise invalid
            if owner != project:
                continue
            if not isinstance(node.get("state"), dict):
                raise invalid
            fields = [node.get(key) for key in ("id", "title", "url", "updatedAt")]
            if not all(isinstance(s, str) and s.strip() for s in [*fields, node["state"].get("name")]):
                raise invalid
            note = _note(node, profile, issue_url, token)
            # Validated UTC timestamps sort chronologically without the trailing Z,
            # even when fractional seconds have different precision.
            revision = node["updatedAt"].removesuffix("Z")
            uid = node["id"]
            if uid not in issues or revision > issues[uid][0]:
                issues[uid] = revision, note
        if not more:
            return [note for _, note in issues.values()]
        if not isinstance(cursor, str) or not cursor.strip() or cursor in cursors:
            raise invalid
        cursors.add(cursor)


def _run(argv, env):
    parser = result.ArgParser(prog="utility-linear-read", allow_abbrev=False)
    parser.add_argument("--url", required=True)
    parser.add_argument("--profile")
    try:
        args = parser.parse_args(argv)
    except result.MechanicError:
        raise ConnectorError("provider", reason="expected --url and --profile")
    if not re.fullmatch(r"https://linear\.app/[\w-]+/project/[\w-]+", args.url):
        raise ConnectorError("provider", reason="use a Linear HTTPS project URL")
    deadline = time.monotonic() + 115  # Reserve five seconds for output before Fetch times out.
    workspace, project, token = _profile(env, args.profile)
    data = _query(token, ACCESS, {"id": project}, deadline)
    organization = data.get("organization")
    if not isinstance(organization, dict) or organization.get("id") != workspace:
        raise ConnectorError("auth", reason="check Linear workspace binding")
    if "project" in data and data["project"] is None:
        raise ConnectorError("not-found", reason="check Linear project visibility")
    target = data.get("project")
    if not isinstance(target, dict) or target.get("id") != project or target.get("url") != args.url:
        raise ConnectorError("auth", reason="check Linear project binding and URL")
    workspace_url = args.url.rpartition("/project/")[0]
    issue_url = re.compile(re.escape(workspace_url) + r"/issue/[A-Za-z0-9_]+-[0-9]+(?:/(?:[\w-]|%[0-9A-Fa-f]{2})+)?")
    return _issues(token, project, deadline, f"linear:{args.profile}", issue_url)


if __name__ == "__main__":
    sys.exit(connector.run_utility(_run, sys.argv[1:], os.environ))
