import http.client
import json
import re
import runpy
import sys
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "script.py"
sys.path.insert(0, str(SCRIPT.parents[3] / "gilberto-core/skills"))
from _lib import connector, frontmatter, integrations, secrets

WORKSPACE = "00000000-0000-4000-8000-000000000001"
PROJECT = "00000000-0000-4000-8000-000000000002"
OTHER = "00000000-0000-4000-8000-000000000003"
URL = "https://linear.app/acme/project/status-abcdef012345"
TOKEN = "synthetic-private-key"
CONFIG = {
    "provider": "linear", "profile": "work", "secret": "keychain:gilberto/linear/work",
    "accounts": [f"workspace:{WORKSPACE}"], "channels": [f"project:{PROJECT}"],
}
ACCESS = {"organization": {"id": WORKSPACE}, "project": {"id": PROJECT, "url": URL}}


@pytest.fixture
def profile(tmp_path, monkeypatch):
    monkeypatch.setenv("GILBERTO_ROOT", str(tmp_path))
    path = tmp_path / "anatomy/integrations/linear/work.md"
    path.parent.mkdir(parents=True)
    path.write_text(frontmatter.dump(CONFIG, ""))
    return path


def test_binding_passes_core_validation(profile):
    assert integrations.validate_integration(profile) == CONFIG


@pytest.fixture
def linear(profile, monkeypatch, capsys):
    lookups, requests, replies = [], [], []

    def get(provider, name):
        lookups.append((provider, name))
        if not replies:
            raise connector.ConnectorError("not-found")
        return TOKEN

    class Connection:
        def __init__(self, host, timeout):
            assert host == "api.linear.app" and 0 < timeout < 120

        def request(self, method, path, body, headers):
            assert (method, path) == ("POST", "/graphql")
            assert headers["Authorization"] == TOKEN
            payload = json.loads(body)
            assert TOKEN not in str(payload)
            assert not re.search(r"\bmutation\b", payload["query"])
            requests.append(payload)

        def getresponse(self):
            reply = replies.pop(0)
            if isinstance(reply, OSError):
                raise reply
            self.status, self.data, *headers = reply
            self.headers = headers[0] if headers else {}
            return self

        def getheader(self, name, default=None):
            return self.headers.get(name, default)

        def read(self):
            return json.dumps(self.data).encode()

        def close(self):
            pass

    monkeypatch.setattr(secrets, "get", get)
    monkeypatch.setattr(http.client, "HTTPSConnection", Connection)

    def invoke(error=None, url=URL, name="work"):
        monkeypatch.setattr(sys, "argv", [str(SCRIPT), f"--url={url}", f"--profile={name}"])
        with pytest.raises(SystemExit) as exit:
            runpy.run_path(str(SCRIPT), run_name="__main__")
        out, err = capsys.readouterr()
        assert TOKEN not in out + err
        result = json.loads(out)
        if error:
            assert exit.value.code == 1 and set(result) == {"errors"}
            failure, = result["errors"]
            assert failure["code"] == error and failure["reason"]
        else:
            assert exit.value.code == 0
            return result["items"]

    return invoke, lookups, requests, replies


@pytest.mark.parametrize("changes", [
    {"provider": "other"}, {"profile": "home"}, {"accounts": []}, {"channels": []},
    {"accounts": ["workspace:Acme"]}, {"channels": ["project:Status"]},
    {"secret": "keychain:gilberto/linear/home"}, {"secret": "keychain:gilberto/slack/work"},
])
def test_unbound_profile_never_resolves_credentials(profile, linear, changes):
    invoke, lookups, requests, _ = linear
    profile.write_text(frontmatter.dump({**CONFIG, **changes}, ""))
    invoke("auth")
    assert not lookups and not requests


def test_missing_profile_cannot_fall_back_to_work(linear):
    invoke, lookups, requests, _ = linear
    invoke("profile-unresolved", name="home")
    assert not lookups and not requests


@pytest.mark.parametrize("url", [URL.replace("https", "http"), URL.replace(".app", ".app.example"), URL + "?key=x"])
def test_invalid_source_stops_before_keychain(linear, url):
    invoke, lookups, requests, _ = linear
    invoke("provider", url=url)
    assert not lookups and not requests


def test_missing_key_stops_before_graphql(linear):
    invoke, lookups, requests, _ = linear
    invoke("auth")
    assert lookups == [("linear", "work")] and not requests


@pytest.mark.parametrize("status, reply, error", [
    (401, {"message": TOKEN}, "auth"),
    (403, {"message": TOKEN}, "auth"),
    (200, {"errors": [{"message": TOKEN, "extensions": {"code": "FORBIDDEN"}}], "data": ACCESS}, "auth"),
    (200, {"data": dict(ACCESS, organization={"id": OTHER})}, "auth"),
    (200, {"data": dict(ACCESS, project={"id": OTHER, "url": URL})}, "auth"),
    (200, {"data": dict(ACCESS, project={"id": PROJECT, "url": URL.replace("acme", "other")})}, "auth"),
    (200, {"data": dict(ACCESS, project=None)}, "not-found"),
])
def test_access_failure_never_lists_issues_or_switches_accounts(linear, status, reply, error):
    invoke, lookups, requests, replies = linear
    replies.append((status, reply))
    invoke(error)
    assert lookups == [("linear", "work")]
    request, = requests
    assert "issues" not in request["query"]


def test_matching_profile_verifies_workspace_and_project_before_issues(linear):
    invoke, lookups, requests, replies = linear
    replies.append((200, {"data": ACCESS}))
    replies.append((200, {"data": {"project": {"id": PROJECT, "issues": {
        "nodes": [], "pageInfo": {"hasNextPage": False, "endCursor": None},
    }}}}))
    assert invoke() == []
    assert lookups == [("linear", "work")]
    query = requests[0]["query"]
    assert re.search(r"organization\s*{\s*id\b", query)
    assert re.search(r"project\s*\(\s*id:\s*\$\w+\s*\)\s*{\s*id\s+url\b", query)
    assert "String!" in query and PROJECT in requests[0]["variables"].values()
    assert "issues" not in query


def issue(number, project=PROJECT):
    return {
        "id": f"10000000-0000-4000-8000-{number:012d}", "project": {"id": project},
        "title": f"Task {number}", "state": {"name": "In Progress"},
        "url": f"https://linear.app/acme/issue/ACM-{number}/task-{number}",
        "updatedAt": "2026-12-01T10:00:00.000Z",
    }


def page(nodes, cursor=None, project=PROJECT):
    issues = {"nodes": nodes, "pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor}}
    return 200, {"data": {"project": {"id": project, "issues": issues}}}


def test_reads_each_project_issue_once_across_overlapping_pages(linear):
    invoke, _, requests, replies = linear
    replies.extend([(200, {"data": ACCESS}), page([issue(1), issue(2)], "opaque+/="),
                    page([issue(2), issue(3), issue(4, OTHER)])])
    assert len(invoke()) == 3
    _, first, second = requests
    query = first["query"]
    assert re.search(r"project\s*\(\s*id:\s*\$\w+\s*\)", query)
    assert re.search(r"issues\s*\([^)]*includeArchived:\s*true", query)
    assert re.search(r"after:\s*\$\w+", query) and "first:" in query
    assert PROJECT in first["variables"].values()
    assert "opaque+/=" in second["variables"].values() and PROJECT in second["variables"].values()
    for field in ("nodes", "id", "title", "state", "name", "url", "updatedAt", "pageInfo", "hasNextPage", "endCursor"):
        assert re.search(rf"\b{field}\b", query)


def test_foreign_issues_are_excluded(linear):
    invoke, _, requests, replies = linear
    replies.extend([(200, {"data": ACCESS}), page([issue(1, OTHER)])])
    assert invoke() == []
    assert len(requests) == 2


@pytest.mark.parametrize("late_page", [
    page([issue(2)], "same"), page([issue(2)], ""), page(None), page([None]),
    page([{"id": issue(2)["id"]}]), page([issue(2)], project=OTHER),
    (200, {"data": {"project": {"id": PROJECT, "issues": {"nodes": []}}}}),
    (200, {**page([issue(2)])[1], "errors": [{"message": TOKEN}]}),
])
def test_invalid_late_page_discards_every_issue(linear, late_page):
    invoke, _, requests, replies = linear
    replies.extend([(200, {"data": ACCESS}), page([issue(1)], "same"), late_page])
    invoke("provider")
    assert len(requests) == 3


THROTTLED = {"errors": [{"message": TOKEN, "extensions": {"code": "RATELIMITED"}}]}


@pytest.mark.parametrize("transient, code", [
    (OSError(TOKEN), "provider"), ((503, {"message": TOKEN}), "provider"),
    ((429, {"message": TOKEN}), "rate-limit"), ((400, THROTTLED), "rate-limit"),
    ((200, THROTTLED), "rate-limit"),
])
def test_exhausted_retries_discard_all_pages(linear, monkeypatch, transient, code):
    invoke, _, requests, replies = linear
    delays = []
    monkeypatch.setattr(time, "sleep", delays.append)
    replies.extend([(200, {"data": ACCESS}), page([issue(1)], "next"), transient, transient, transient])
    invoke(code)
    assert len(requests) == 5 and requests[2] == requests[3] == requests[4]
    assert len(delays) == 2 and 0 < delays[0] < delays[1] and sum(delays) < 120


def test_transient_recovery_does_not_restart_capture(linear, monkeypatch):
    invoke, _, requests, replies = linear
    monkeypatch.setattr(time, "sleep", lambda delay: None)
    replies.extend([(503, {}), (200, {"data": ACCESS}), page([issue(1)], "next"),
                    (400, THROTTLED), page([issue(2)])])
    assert len(invoke()) == 2
    assert requests[0] == requests[1] and requests[3] == requests[4]


def test_fetch_deadline_shared_across_pages(linear, monkeypatch):
    invoke, _, requests, replies = linear
    replies.extend([(200, {"data": ACCESS}), page([issue(1)], "next")])
    monkeypatch.setattr(time, "monotonic", lambda: 120 if len(requests) >= 2 else 0)
    invoke("provider")
    assert len(requests) == 2


def test_retry_after_beyond_fetch_deadline_stops_without_sleep(linear, monkeypatch):
    invoke, _, requests, replies = linear
    monkeypatch.setattr(time, "sleep", lambda delay: pytest.fail("retry exceeds Fetch deadline"))
    replies.extend([(200, {"data": ACCESS}), (429, {}, {"Retry-After": "600"})])
    invoke("rate-limit")
    assert len(requests) == 2


def read_note(linear, node, name="work"):
    invoke, _, _, replies = linear
    project = node["project"]["id"]
    access = dict(ACCESS, project={"id": project, "url": URL})
    replies.extend([(200, {"data": access}), page([node], project=project)])
    note, = invoke(name=name)
    return note


def test_note_renders_literal_title_and_state_with_direct_link(linear):
    node = dict(issue(1), title="Ship [x](bad)\n# <img> 🚀", state={"name": "*Done* `now`"})
    note = read_note(linear, node)
    assert set(note) == {"id", "markdown"}
    metadata, body = frontmatter.parse(note["markdown"])
    assert metadata == {
        "type": "intelligence-source", "source_profile": "linear:work",
        "created": "2026-12-01", "source": node["url"],
    }
    assert body == (
        r"# Ship \[x\]\(bad\) \# \<img\> 🚀" "\n\n"
        r"State: \*Done\* \`now\`" "\n\n"
        f"<{node['url']}>\n"
    )


def test_note_id_replays_but_changes_on_each_revision_even_when_state_returns(linear):
    initial = issue(1)
    done = dict(initial, state={"name": "Done"}, updatedAt="2026-12-01T10:00:00.001Z")
    reopened = dict(initial, updatedAt="2026-12-01T10:00:00.002Z")
    first = read_note(linear, initial)
    assert read_note(linear, initial) == first
    assert len({first["id"], read_note(linear, done)["id"], read_note(linear, reopened)["id"]}) == 3


def test_note_id_is_scoped_to_profile_project_and_issue(profile, linear):
    first = read_note(linear, issue(1))
    sibling = read_note(linear, issue(2))
    home = dict(CONFIG, profile="home", secret="keychain:gilberto/linear/home")
    profile.with_name("home.md").write_text(frontmatter.dump(home, ""))
    personal = read_note(linear, issue(1), "home")
    profile.write_text(frontmatter.dump(dict(CONFIG, channels=[f"project:{OTHER}"]), ""))
    moved = read_note(linear, issue(1, OTHER))
    assert len({note["id"] for note in (first, sibling, personal, moved)}) == 4
    assert frontmatter.parse(personal["markdown"])[0]["source_profile"] == "linear:home"


@pytest.mark.parametrize("changes", [
    {"url": "https://linear.app.example/acme/issue/ACM-2"},
    {"url": "https://linear.app/other/issue/ACM-2"}, {"url": URL},
    {"url": "http://linear.app/acme/issue/ACM-2"},
    {"url": issue(2)["url"] + ">\n[bad](x)"}, {"url": issue(2)["url"] + "?key=x"},
    {"updatedAt": "2026-02-31T10:00:00.000Z"}, {"updatedAt": "yesterday"},
    {"id": "bad-id"}, {"title": "\ud800"}, {"state": {"name": "\udfff"}},
    {"title": f"leaked {TOKEN}"}, {"state": {"name": TOKEN}},
    {"url": f"https://linear.app/acme/issue/ACM-2/{TOKEN}"},
])
def test_unsafe_note_discards_whole_capture(linear, changes):
    invoke, _, _, replies = linear
    replies.extend([(200, {"data": ACCESS}), page([issue(1), {**issue(2), **changes}])])
    invoke("provider")
