import argparse
import datetime
import json
import os
import re
import runpy
import subprocess
import sys
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "script.py"
REPO = "team-1/my.repo_v2"
ISSUE = f"https://github.com/{REPO}/issues/42"
PR = f"https://github.com/{REPO}/pull/42"
ITEM = {"number": 42, "title": "Brief", "body": "Notes", "state": "open"}


@pytest.fixture
def read(monkeypatch, capsys, tmp_path):
    calls = []
    monkeypatch.setattr(os, "environ", {"HOME": str(tmp_path), "GH_HOST": "other.invalid"})
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setattr(time, "sleep", lambda _: None)

    def invoke(url=ISSUE, profile="default", *, payload=ITEM, failure=None, error=None):
        def gh(args, **opts):
            assert isinstance(args, (list, tuple)) and args[0] == "gh"
            assert not opts.get("shell") and opts["timeout"] > 0
            calls.append(args[1:])
            if isinstance(failure, Exception):
                raise failure
            parser = argparse.ArgumentParser()
            parser.add_argument("--hostname", default=opts.get("env", os.environ).get("GH_HOST"))
            if list(args[1:3]) == ["auth", "status"]:
                parser.add_argument("--active", action="store_true", required=True)
                parser.add_argument("--no-refresh", action="store_true", required=True)
                assert parser.parse_args(args[3:]).hostname == "github.com"
                return subprocess.CompletedProcess(args, 0, "", "")
            parser.add_argument("--method", "-X", default="GET")
            parser.add_argument("endpoint")
            request = parser.parse_args(args[2:])
            assert args[1] == "api" and request.hostname == "github.com" and request.method == "GET"
            path = url.removeprefix("https://github.com/").replace("/pull/", "/pulls/")
            assert request.endpoint.lstrip("/") == f"repos/{path}"
            body = payload if isinstance(payload, str) else json.dumps(payload)
            if failure:
                body = '{"message":"private"}'
            return subprocess.CompletedProcess(args, int(bool(failure)), body, failure or "")

        monkeypatch.setattr(subprocess, "run", gh)
        argv = [str(SCRIPT), f"--url={url}"]
        if profile is not None:
            argv.append(f"--profile={profile}")
        monkeypatch.setattr(sys, "argv", argv)
        with pytest.raises(SystemExit) as exit:
            runpy.run_path(str(SCRIPT), run_name="__main__")
        out, err = capsys.readouterr()
        assert exit.value.code == (1 if error else 0), (out, err)
        assert "private" not in out + err
        result = json.loads(out)
        if error:
            assert "items" not in result
            problem, = result["errors"]
            assert problem["code"] == error and problem["reason"].strip()
        return result

    invoke.calls = calls
    return invoke


@pytest.mark.parametrize("url,payload", [(ISSUE, ITEM), (PR, dict(ITEM, merged=False))])
def test_one_read_only_request(read, url, payload):
    read(url, payload=payload)
    assert [call[0] for call in read.calls] == ["auth", "api"]


@pytest.mark.parametrize("url", [
    ISSUE.replace("https:", "http:"), ISSUE.replace("github.com", "github.com.example"),
    ISSUE.replace("github.com", "private@github.com"), ISSUE.replace("github.com", "github.com:443"),
    ISSUE.replace(REPO, "team/.."), ISSUE.replace(REPO, "team/a%2Fb"), ISSUE.replace(REPO, "team/$(id)"),
    ISSUE.replace("issues", "pulls"), ISSUE + "/comments", ISSUE + "?token=private", PR + "#discussion",
    ISSUE[:-2] + "0", ISSUE[:-2] + "-1", PR + "\n",
])
def test_invalid_link_never_calls_gh(read, url):
    read(url, error="provider")
    assert not read.calls


@pytest.mark.parametrize("profile", [None, "", "work"])
def test_only_explicit_default_reaches_gh(read, profile):
    read(profile=profile, error="profile-unresolved")
    assert not read.calls


@pytest.mark.parametrize("failure,code", [
    ("To get started with GitHub CLI, please run: gh auth login", "auth"),
    ("gh: Bad credentials (HTTP 401)", "auth"),
    ("gh: Resource not accessible by integration (HTTP 403)", "auth"),
    ("gh: Not Found (HTTP 404)", "not-found"),
    ("gh: API rate limit exceeded (HTTP 403)", "rate-limit"),
    ("gh: Too Many Requests (HTTP 429)", "rate-limit"),
])
def test_safe_errors_and_bounded_retry(read, failure, code):
    read(failure=failure + "\nprivate", error=code)
    assert sum(call[0] == "api" for call in read.calls) == (3 if code == "rate-limit" else 1)


@pytest.mark.parametrize("failure", [
    FileNotFoundError("private"), subprocess.TimeoutExpired(["gh", "private"], 10),
])
def test_unavailable_cli(read, failure):
    read(failure=failure, error="provider")
    assert 1 <= len(read.calls) <= 3


@pytest.mark.parametrize("payload", [
    "private{", [], {}, dict(ITEM, number=43), dict(ITEM, title=None),
    dict(ITEM, body={}), dict(ITEM, state="unknown"), dict(ITEM, pull_request={"url": "private"}),
])
def test_malformed_or_wrong_issue(read, payload):
    read(payload=payload, error="provider")


def test_invalid_merge_flag(read):
    read(PR, payload=dict(ITEM, merged="false"), error="provider")


def snapshot(read, url=ISSUE, **fields):
    result = read(url, payload={**ITEM, **fields})
    from _lib import frontmatter

    item, = result["items"]
    assert set(item) == {"id", "markdown"}
    assert isinstance(item["id"], str) and item["id"].strip()
    meta, body = frontmatter.parse(item["markdown"])
    assert meta["type"] == "intelligence-source"
    assert meta["source"] == url and meta["source_profile"] == "github:default"
    assert meta["created"] == datetime.date.today().isoformat()
    return item["id"], meta, body


@pytest.mark.parametrize("url,fields,state", [
    (ISSUE, {}, "open"),
    (ISSUE, {"state": "closed"}, "closed"),
    (PR, {"merged": False}, "open"),
    (PR, {"state": "closed", "merged": False}, "closed"),
    (PR, {"state": "closed", "merged": True}, "merged"),
])
def test_snapshot_fields(read, url, fields, state):
    _, meta, body = snapshot(read, url, **fields)
    assert meta["state"] == state
    assert f"]({url})" in body or f"<{url}>" in body
    text = body.replace(url, "")
    assert REPO in text and "42" in text
    assert re.search(r"\bissue\b" if url == ISSUE else r"\b(pr|pull request)\b", text, re.I)
    assert ITEM["title"] in text and ITEM["body"] in text


@pytest.mark.parametrize("empty", [None, ""])
def test_empty_description(read, empty):
    _, meta, body = snapshot(read, PR, body=empty, merged=False)
    assert meta["state"] == "open" and PR in body and ITEM["title"] in body
    assert "None" not in body and "null" not in body


def test_description_cannot_set_metadata_or_break_out_of_literal_text(read):
    description = "---\nstate: closed\nforged: yes\n---\n```\n````\n~~~\n![image](https://example.org)"
    _, meta, body = snapshot(read, body=description)
    assert meta["state"] == "open" and "forged" not in meta
    # A fence must outlast the embedded four backticks and three tildes.
    literals = re.findall(r"^(`{5,}|~{4,})[^\n]*\n(.*?)^\1[ \t]*$", body, re.M | re.S)
    indented = "\n".join("    " + line for line in description.splitlines())
    assert indented in body or any(description in text for _, text in literals)


def test_id_ignores_capture_date_and_unrelated_provider_fields(read, monkeypatch):
    first, meta, _ = snapshot(read)

    class Tomorrow(datetime.date):
        @classmethod
        def today(cls):
            return super().today() + datetime.timedelta(days=1)

    monkeypatch.setattr(datetime, "date", Tomorrow)
    replay, later, _ = snapshot(read, comments=3)
    assert meta["created"] != later["created"] and first == replay


def test_distinct_snapshot_ids(read):
    ids = {
        snapshot(read)[0],
        snapshot(read, ISSUE.replace(REPO, "team-1/other"))[0],
        snapshot(read, title="Revision")[0],
        snapshot(read, body="Revision")[0],
        snapshot(read, state="closed")[0],
        snapshot(read, PR, merged=False)[0],
        snapshot(read, PR, state="closed", merged=False)[0],
        snapshot(read, PR, state="closed", merged=True)[0],
    }
    assert len(ids) == 8


@pytest.mark.parametrize("field", ["title", "body"])
def test_malformed_unicode_cannot_reach_vault(read, field):
    read(payload={**ITEM, field: "\ud800"}, error="provider")
