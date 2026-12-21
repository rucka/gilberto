"""REFLECT CLI reuses an existing Fetch declaration and the real Slack reader."""
import json
import os
import subprocess
import sys
from datetime import datetime

import pytest

from rf_helpers import DAY, SCRIPT
DATE = "2026-03-05"

URL = "https://acme.slack.com/archives/C123ABCDE/p1772697600123456"
ROOT = "1772697600.123456"  # First second of 2026-03-05 Pacific.
REPLY = "1772697614.432100"
EDIT = "1772697712.111111"
SRC = {"id": "team", "adapter": "fetch-source",
       "source": {"pillar": "work", "contributor": "slack", "source_id": "team-updates"}}


def declare(vault, urls=(URL,), fields=""):
    path = vault / "anatomy/playbooks/work/sources/slack.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(f'```yaml\n"{url}":\n  provider: slack\n  source_id: team-updates\n{fields}```\n' for url in urls))
    return path


@pytest.fixture
def fixture_slack(rf_skills, rf_vault, tmp_path):
    (rf_vault / "anatomy/plugins.md").write_text("| connector-slack | Slack |\n")
    (rf_vault / "work").mkdir()
    (rf_vault / "work/work.md").write_text("---\nconnectors: {slack: chosen}\n---\n")
    (rf_vault / "anatomy/preferences.md").write_text("## Integrations\nslack: never-selected\n")
    config = rf_vault / "anatomy/playbooks/reflect/day/external-sources.md"
    config.write_text('---\nevent: "day"\njournal_zone: "America/Los_Angeles"\nexternal_sources: ' + json.dumps([SRC]) + "\n---\n")
    declare(rf_vault)
    fake = tmp_path / "fake"
    fake.mkdir()
    log = tmp_path / "calls"
    inject = fake / "sitecustomize.py"
    inject.write_text("""
import http.client
import json
import os
from urllib.parse import parse_qs, urlsplit

class Connection:
    status = 200
    def __init__(self, host, timeout):
        assert host == "slack.com"
    def request(self, method, path, headers):
        u = urlsplit(path)
        q = parse_qs(u.query)
        with open(os.environ["SLACK_FIXTURE_LOG"], "a") as f:
            f.write(json.dumps([method, u.path, q]) + "\\n")
        assert headers["Authorization"] == "Bearer synthetic-slack-token"
        if u.path == "/api/auth.test":
            assert method == "POST"
            self.data = {"ok": True, "team_id": "T01234567", "url": "https://acme.slack.com/"}
        else:
            assert method == "GET" and u.path == "/api/conversations.replies"
            assert q["channel"] == ["C123ABCDE"]
            self.data = json.loads(os.environ["SLACK_FIXTURE_PAGE"])
    def getresponse(self):
        return self
    def read(self, size=None):
        return json.dumps(self.data).encode()
    def close(self):
        pass
http.client.HTTPSConnection = Connection
""")
    cred = tmp_path / ".config/gilberto/secrets/slack/chosen.env"
    cred.parent.mkdir(parents=True)
    cred.write_text('GILBERTO_SECRET="synthetic-slack-token"\n')
    cred.chmod(0o600)
    env = {"HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path / ".config"),
           "PYTHONPATH": str(fake), "GILBERTO_ROOT": str(rf_vault),
           "GILBERTO_SKILLS_DIR": str(rf_skills), "PYTHONDONTWRITEBYTECODE": "1",
           "GILBERTO_UNATTENDED": "1", "SLACK_FIXTURE_LOG": str(log), "TZ": "Asia/Tokyo",
           "STUB_ENTITIES": ""}
    def invoke(step, *args, page=None, date=DATE):
        day_arg = [f"--date={date}"] if date else []
        p = subprocess.run([sys.executable, str(SCRIPT), "day", step, *day_arg, *args],
                           env={**env, "SLACK_FIXTURE_PAGE": json.dumps(page)}, capture_output=True, text=True)
        assert "synthetic-slack-token" not in p.stdout + p.stderr
        return p.returncode, json.loads(p.stdout)
    return invoke, log


def page(text="new reply", edited=False):
    opening = {"ts": ROOT, "text": "old context", "user": "U123ABCDE", "reply_count": 1}
    reply = {"ts": REPLY, "thread_ts": ROOT, "text": text, "user": "U123ABCDE"}
    if edited:
        reply["edited"] = {"ts": EDIT}
    return {"ok": True, "messages": [opening, reply]}


def test_exact_source_collect_edit_and_unchanged_replay(fixture_slack, rf_vault, tmp_path):
    run, log = fixture_slack
    code, out = run("prepare")
    assert code == 0 and not log.exists()
    assert out["externalSources"] == [{"id": "team", "status": "EXTERNAL_INPUT_MISSING"}]
    code, out = run("collect-external", "--source=team", page=page())
    assert code == 0, out
    assert len(out["written"]) == 1
    assert (rf_vault / out["written"][0]).stat().st_mode & 0o777 == 0o600
    code, out = run("prepare")
    ready, = out["externalSources"]
    message = next(i for i in ready["items"] if i["text"] == "new reply")
    permalink = URL.replace("697600123456", "697614432100")
    assert message["url"] == permalink
    assert len(log.read_text().splitlines()) == 2  # Prepare remains offline.
    analysis = tmp_path / "analysis.json"
    analysis.write_text(json.dumps({"team": {"fingerprint": ready["fingerprint"], "decided": [],
        "happened": [{"text": "Talked", "item_ids": [message["id"]]}], "open": []}}))
    file_arg = f"--external-analysis-file={analysis}"
    assert run("write", file_arg)[0] == 0 and permalink in (rf_vault / DAY).read_text()
    assert run("collect-external", "--source=team", page=page())[1]["written"] == []
    assert run("prepare")[1]["externalSources"] == [{"id": "team", "status": "unchanged"}]
    assert run("collect-external", "--source=team", page=page("edited reply", edited=True))[0] == 0
    ready2, = run("prepare")[1]["externalSources"]
    message2 = next(i for i in ready2["items"] if i["id"] == message["id"])
    assert message2["revision"] != message["revision"] and message2["text"] == "edited reply"
    assert not list(rf_vault.rglob("_state.json"))


@pytest.mark.parametrize("problem", ("duplicate", "absent", "scoped", "wrong-provider", "bad-profile", "mcp"))
def test_lookup_rejects_before_network(problem, fixture_slack, rf_vault):
    run, log = fixture_slack
    if problem == "duplicate":
        declare(rf_vault, (URL, URL))
    elif problem == "absent":
        declare(rf_vault).unlink()
    elif problem == "scoped":
        p = rf_vault / "anatomy/integrations/slack/chosen.md"
        p.parent.mkdir(parents=True)
        p.write_text("---\nscope: work\n---\n")
    elif problem == "wrong-provider":
        p = declare(rf_vault)
        p.write_text(p.read_text().replace("provider: slack", "provider: gmail"))
    elif problem == "bad-profile":
        declare(rf_vault, fields="  profile: SECRET-FIXTURE-DO-NOT-SHOW\n")
    else:
        (rf_vault / "anatomy/plugins.md").unlink()
        declare(rf_vault, fields="  fallback: mcp\n")
    code, out = run("collect-external", "--source=team", page=page())
    assert code == 1 and "SECRET-FIXTURE-DO-NOT-SHOW" not in json.dumps(out)
    assert not log.exists()


def test_day_does_not_export_older_or_future_revisions(fixture_slack, rf_vault):
    run, _ = fixture_slack
    day = page()
    day["messages"][0]["reply_count"] = 2
    day["messages"].append({"ts": "1772784000.000000", "thread_ts": ROOT,
                            "text": "next day", "user": "U123ABCDE"})
    assert run("collect-external", "--source=team", page=day)[0] == 0
    assert "next day" not in json.dumps(run("prepare")[1])


def test_denial_keeps_old_intake_and_binding_change_hides_it(fixture_slack, rf_vault):
    run, _ = fixture_slack
    assert run("collect-external", "--source=team", page=page())[0] == 0
    folder = rf_vault / "journal/external-inbox" / DATE
    intake = folder / "team.json"
    old = intake.read_bytes()
    assert run("collect-external", "--source=team", page={"ok": False, "error": "missing_scope"})[0] == 1
    assert intake.read_bytes() == old
    declare(rf_vault, fields="  profile: alternate\n")
    out = run("prepare")[1]
    assert out["externalSources"] == [{"id": "team", "status": "INVALID_EXTERNAL_INPUT"}]
    assert "new reply" not in json.dumps(out)

@pytest.mark.parametrize(("day", "start", "end", "elapsed"), [
    ("2026-03-05", "2026-03-05T08:00:00+00:00", "2026-03-06T08:00:00+00:00", 24),
    ("2026-03-08", "2026-03-08T08:00:00+00:00", "2026-03-09T07:00:00+00:00", 23),
    ("2026-11-01", "2026-11-01T07:00:00+00:00", "2026-11-02T08:00:00+00:00", 25),
])
def test_local_day_window_includes_only_half_open_range(day, start, end, elapsed, fixture_slack, rf_vault):
    run, _ = fixture_slack
    start_seconds, end_seconds = (int(datetime.fromisoformat(v).timestamp()) for v in (start, end))
    root_ts = f"{start_seconds - 1}.999999"
    root = {"ts": root_ts, "text": "old root", "reply_count": 4}
    rows = [root]
    for ts, text in [(f"{start_seconds}.000000", "at start"), (f"{end_seconds - 1}.999999", "last microsecond"),
                     (f"{end_seconds}.000000", "at end"), (f"{end_seconds + 1}.000000", "after end")]:
        rows.append({"ts": ts, "thread_ts": root_ts, "text": text})
    declare(rf_vault, (URL.rsplit("/p", 1)[0] + "/p" + root_ts.replace(".", ""),))
    code, out = run("collect-external", "--source=team", date=day, page={"ok": True, "messages": rows})
    assert code == 0, out
    saved = json.loads((rf_vault / out["written"][0]).read_text())
    assert saved["window"] == {"date": day, "zone": "America/Los_Angeles", "start_utc": start, "end_utc": end}
    assert [i["text"] for i in saved["items"]] == ["at start", "last microsecond"]
    assert end_seconds - start_seconds == elapsed * 3600
    assert "covered" not in saved and "cursor" not in saved


@pytest.mark.parametrize("zone", ["", "localtime", "../UTC", "Asia/Not-a-city"])
def test_missing_or_invalid_vault_zone_fails_before_network(zone, fixture_slack, rf_vault):
    run, log = fixture_slack
    config = rf_vault / "anatomy/playbooks/reflect/day/external-sources.md"
    line = 'journal_zone: "America/Los_Angeles"\n'
    config.write_text(config.read_text().replace(line, f"journal_zone: {json.dumps(zone)}\n" if zone else ""))
    code, out = run("collect-external", "--source=team", page=page())
    assert code == 1 and out["errors"][0]["code"] == "INVALID_EXTERNAL_CONFIG"
    assert not log.exists()


def test_explicit_date_required_and_changed_zone_invalidates_intake(fixture_slack, rf_vault):
    run, log = fixture_slack
    assert run("collect-external", "--source=team", date=None)[0] == 1
    assert not log.exists()
    assert run("collect-external", "--source=team", page=page())[0] == 0
    config = rf_vault / "anatomy/playbooks/reflect/day/external-sources.md"
    config.write_text(config.read_text().replace("America/Los_Angeles", "Europe/Rome"))
    result = run("prepare")[1]
    assert result["externalSources"] == [{"id": "team", "status": "INVALID_EXTERNAL_INPUT"}]
