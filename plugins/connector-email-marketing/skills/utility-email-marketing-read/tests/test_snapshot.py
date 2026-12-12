import http.client
import json
import runpy
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL.parents[2] / "gilberto-core/skills"))
from _lib import frontmatter, secrets

KEY = "synthetic-secret"
CAMPAIGN = {"name": "Issue 7", "status": "5", "sdate": "2026-09-10T09:00:00+05:30"}
TOTALS = {
    "status": 5, "sendAmt": 50, "uniqueOpens": 17, "subscriberClicks": 3,
    "unsubscribes": 0, "totalBounces": None,
    "opens": 32, "clicks": 11, "openRate": "34%", "recipient": "private@example.org",
}


@pytest.fixture
def snapshot(tmp_path, monkeypatch, capsys):
    directory = tmp_path / "anatomy/integrations/email-marketing"
    directory.mkdir(parents=True)
    monkeypatch.setenv("GILBERTO_ROOT", str(tmp_path))
    secret = json.dumps({"url": "https://news.api-us1.com", "key": KEY})
    monkeypatch.setattr(secrets, "get", lambda *_: secret)
    connection = Mock()
    monkeypatch.setattr(http.client, "HTTPSConnection", connection)

    def run(campaign=CAMPAIGN, totals=TOTALS, profile="work", number="123", error=False):
        config = {"provider": "email-marketing", "profile": profile, "accounts": ["news"],
                  "secret": f"keychain:gilberto/email-marketing/{profile}"}
        (directory / f"{profile}.md").write_text(frontmatter.dump(config, ""))
        metadata = {"campaign": campaign | {"id": number}}
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.read.side_effect = [json.dumps(metadata).encode(), json.dumps(totals).encode()]
        script = str(SKILL / "script.py")
        monkeypatch.setattr(sys, "argv", [script, f"--url=activecampaign:{number}", f"--profile={profile}"])
        with pytest.raises(SystemExit) as exit_status:
            runpy.run_path(script, run_name="__main__")
        out, err = capsys.readouterr()
        for private in (KEY, "private@example.org", "34%", "sendAmt", "subscriberClicks"):
            assert private not in out + err
        assert exit_status.value.code == int(error)
        payload = json.loads(out)
        if error:
            assert "items" not in payload and payload["errors"][0]["code"] == "provider"
            return
        [item] = payload["items"]
        return item

    return run


def test_lifetime_snapshot(snapshot):
    start = datetime.now(timezone.utc) - timedelta(seconds=1)
    item = snapshot()
    fields, body = frontmatter.parse(item["markdown"])
    assert fields["type"] == "intelligence-source"
    assert fields["source"] == "activecampaign:123"
    assert fields["source_profile"] == "email-marketing:work"
    assert fields["created"]
    lines = body.splitlines()
    captured, = [line.removeprefix("Captured: ") for line in lines if line.startswith("Captured: ")]
    assert start <= datetime.fromisoformat(captured) <= datetime.now(timezone.utc)
    assert body == f"""# Issue 7

Account: news
Campaign ID: 123
Sent: 2026-09-10T09:00:00+05:30
Captured: {captured}

## Lifetime (bots included)

- Sends: 50
- Unique opens: 17
- Unique clickers: 3
- Unsubscribes: 0
- Bounces: unavailable
"""


def test_identity_depends_only_on_profile_and_campaign(snapshot):
    original = snapshot()
    updated = snapshot(CAMPAIGN | {"name": "Retitled"}, TOTALS | {"totalBounces": 2})
    assert original["id"] and original["id"] == updated["id"]
    assert "Bounces: 2" in updated["markdown"]
    assert original["id"] != snapshot(profile="other")["id"]
    assert original["id"] != snapshot(number="124")["id"]


@pytest.mark.parametrize("change", [
    {"name": " "}, {"name": f"Newsletter {KEY}"}, {"name": "Issue\n# Forged"},
    {"sdate": "2026-09-10T09:00:00"}, {"sdate": "2026-02-31T12:00:00Z"},
])
def test_rejects_bad_metadata(snapshot, change):
    snapshot(campaign=CAMPAIGN | change, error=True)


@pytest.mark.parametrize("change", [
    {"sendAmt": -1}, {"uniqueOpens": True}, {"subscriberClicks": 1.5},
    {"unsubscribes": "1"}, {"totalBounces": []}, {"status": 1}, {"campaignId": "999"},
])
def test_rejects_bad_report(snapshot, change):
    snapshot(totals=TOTALS | change, error=True)


def test_rejects_unrecognized_report(snapshot):
    snapshot(totals={"error": KEY}, error=True)
