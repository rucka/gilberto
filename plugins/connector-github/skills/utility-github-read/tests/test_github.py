import argparse
import json
import os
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
                parser.add_argument("--active", action="store_true")
                assert parser.parse_args(args[3:]).hostname == "github.com"
                return subprocess.CompletedProcess(args, 0, "", "")
            parser.add_argument("--method", "-X", default="GET")
            parser.add_argument("endpoint")
            request = parser.parse_args(args[2:])
            assert args[1] == "api" and request.hostname == "github.com" and request.method == "GET"
            kind = "pulls" if url == PR else "issues"
            assert request.endpoint.lstrip("/") == f"repos/{REPO}/{kind}/42"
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
    assert [call[0] for call in read.calls] in (["api"], ["auth", "api"])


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
