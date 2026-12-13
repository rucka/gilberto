import base64
import json
import os
import runpy
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

SKILL = Path(__file__).resolve().parents[1]
PLUGINS = SKILL.parents[2]
CORE = PLUGINS / "gilberto-core/skills"
AGENDA = "gilberto-capability-journey-agenda"
NOTE = "journey/2026/12/2026-12-12.md"
STATE = "anatomy/playbooks/journey/sources/core/_state.json"
DAY = ["--date", "2026-12-12", "--timezone", "Europe/Rome"]
REFRESH = ["--refresh", *DAY]
EMPTY = '<multistatus xmlns="DAV:"/>'
MEMBER = """<response><href>/work/a.ics</href><propstat>
<prop><calendar-data xmlns="urn:ietf:params:xml:ns:caldav">BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:one
DTSTAMP:20261001T000000Z
DTSTART:20261212T080000Z
DURATION:PT30M
SUMMARY:Meeting
END:VEVENT
END:VCALENDAR</calendar-data></prop><status>HTTP/1.1 200 OK</status>
</propstat></response>"""
FULL = f'<multistatus xmlns="DAV:">{MEMBER}</multistatus>'


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_marketplace_skills():
    marketplace = json.loads((PLUGINS.parent / ".claude-plugin/marketplace.json").read_text())
    for name, skill in (("connector-caldav", SKILL.name), ("gilberto-core", AGENDA)):
        source, = [p["source"] for p in marketplace["plugins"] if p["name"] == name]
        plugin = PLUGINS.parent / source
        manifest = json.loads((plugin / ".claude-plugin/plugin.json").read_text())
        assert manifest["name"] == name and f"./skills/{skill}" in manifest["skills"]
        assert (plugin / "skills" / skill / "SKILL.md").is_file()


@pytest.fixture
def vault(tmp_path, monkeypatch, dav_server):
    root = tmp_path / "vault"
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("PATH", "")
    monkeypatch.setenv("GILBERTO_ROOT", str(root))
    monkeypatch.setenv("GILBERTO_UNATTENDED", "1")
    monkeypatch.delenv("GILBERTO_CORE_SKILLS", raising=False)
    monkeypatch.syspath_prepend(str(CORE))
    from _lib import frontmatter, secrets

    write(root / STATE, '{"keep":{"fetched":["abc"]}}\n')
    write(root / "anatomy/preferences.md", "## Integrations\ncaldav: work\n")
    write(root / "anatomy/templates/journey/day/day.md", "---\ntype: journey-day\ntopics: []\n---\n# My day\n")
    (root / "journey").mkdir()
    for profile in ("work", "local", "explicit"):
        config = dict(provider="caldav", profile=profile, channels=[dav_server.url],
                      secret=f"keychain:gilberto/caldav/{profile}")
        write(root / f"anatomy/integrations/caldav/{profile}.md", frontmatter.dump(config, ""))
        secrets.set("caldav", profile, f"{profile}:fake-password")
    dav_server.responses = [(207, FULL)]
    return root


@pytest.fixture
def cli(monkeypatch, capsys, vault):
    def invoke(*args, error=None):
        state = (vault / STATE).read_bytes()
        monkeypatch.setattr(sys, "argv", [str(SKILL / "script.py"), *args])
        with pytest.raises(SystemExit) as exit:
            runpy.run_path(sys.argv[0], run_name="__main__")
        out, err = capsys.readouterr()
        assert exit.value.code == (1 if error else 0), (out, err)
        assert (vault / STATE).read_bytes() == state
        assert "Traceback" not in err and "fake-password" not in out + err
        assert "private response" not in out + err
        data = json.loads(out)
        if error:
            failure, = data["errors"]
            assert failure["code"] == error and failure["fix"]
        else:
            return data["items"]

    return invoke


def test_read_only_then_refresh_repeat_and_clear(cli, vault, dav_server):
    items = cli(*DAY, f"--url={dav_server.url}", "--profile=work")
    note = vault / NOTE
    assert len(items) == 1 and not note.exists()
    assert cli(*REFRESH) == items
    assert "# My day" in note.read_text() and "09:00–09:30 Meeting" in note.read_text()
    write(note, note.read_text() + "\n- Manual\n")
    os.utime(note, (1, 1))
    before = note.read_bytes(), note.stat().st_mtime_ns
    assert cli(*REFRESH) == items
    assert (note.read_bytes(), note.stat().st_mtime_ns) == before
    dav_server.responses = [(207, FULL.replace("Meeting", "Personal"))]
    cli(*REFRESH, "--profile", "local")
    dav_server.responses = [(207, EMPTY)]
    assert cli(*REFRESH) == []
    text = note.read_text()
    assert "Meeting" not in text and "Manual" in text and "Personal" in text


@pytest.mark.parametrize("zone, clock", [("Europe/Rome", "233000"), ("America/New_York", "003000")])
def test_report_covers_floating_meetings_but_refresh_only_keeps_local_day(cli, vault, dav_server, zone, clock):
    meeting = f"20261212T{clock}"
    adjacent = MEMBER.replace("UID:one", "UID:other").replace("20261212T080000Z", "20261213T000000")
    response = FULL.replace("20261212T080000Z", meeting).replace("</multistatus>", adjacent + "</multistatus>")
    dav_server.responses = [(207, response)]
    item, = cli("--refresh", "--date", "2026-12-12", "--timezone", zone)
    (_, _, body), = dav_server.requests
    window = ET.fromstring(body).find(".//{urn:ietf:params:xml:ns:caldav}time-range")
    # Servers can treat floating times as UTC before returning calendar data.
    assert window.get("start") <= meeting + "Z" < window.get("end")
    assert f"{clock[:2]}:30" in (vault / NOTE).read_text()
    assert "2026-12-12T" in item["markdown"]


def test_nearest_binding_and_explicit_override(cli, vault, dav_server):
    write(vault / "journey/journey.md", "---\nconnectors: {caldav: work}\n---\n")
    write(vault / "journey/team/team.md", "---\nconnectors: {caldav: local}\n---\n")
    for profile, args in [("local", []), ("explicit", ["--profile", "explicit"])]:
        item, = cli(*REFRESH, "--target", "journey/team", *args)
        assert f"caldav:{profile}" in item["markdown"]
        auth = dav_server.requests[-1][1]["Authorization"]
        assert base64.b64decode(auth.removeprefix("Basic ")) == f"{profile}:fake-password".encode()


@pytest.mark.parametrize("status, body, code", [
    (401, "private response", "auth"),
    (404, "private response", "not-found"),
    (429, "private response", "rate-limit"),
    (207, FULL.replace("</multistatus>", "<response/></multistatus>"), "provider"),
    (207, FULL.replace("DTSTART", "BADSTART"), "provider"),
], ids=["auth", "not-found", "rate-limit", "partial", "invalid-event"])
def test_failure_preserves_existing_snapshot(cli, vault, dav_server, status, body, code):
    cli(*REFRESH)
    before = (vault / NOTE).read_bytes()
    dav_server.responses = [(status, body)]
    dav_server.requests.clear()
    cli(*REFRESH, error=code)
    assert (vault / NOTE).read_bytes() == before
    assert len(dav_server.requests) == (3 if status == 429 else 1)


def test_unresolved_and_disabled_do_not_read(cli, vault, dav_server):
    (vault / "anatomy/preferences.md").unlink()
    write(vault / NOTE, "Manual\n")
    cli(*REFRESH, error="profile-unresolved")
    write(vault / "anatomy/plugins.md", "| connector-caldav | 1 | 2026-12-12 | no | |\n")
    cli(*REFRESH, "--profile", "work", error="provider")
    assert not dav_server.requests and (vault / NOTE).read_bytes() == b"Manual\n"


@pytest.mark.parametrize("field, value", [
    ("provider", "other"), ("profile", "local"), ("secret", "keychain:gilberto/caldav/local"),
    ("channels", []), ("channels", ["https://a.example/", "https://b.example/"]),
])
def test_rejects_mismatched_configuration(cli, vault, dav_server, field, value):
    from _lib import frontmatter

    path = vault / "anatomy/integrations/caldav/work.md"
    config, _ = frontmatter.parse(path.read_text())
    config[field] = value
    write(path, frontmatter.dump(config, ""))
    cli(*REFRESH, error="provider")
    assert not dav_server.requests and not (vault / NOTE).exists()


def test_never_forward_credentials_to_url_override(cli, dav_server):
    cli("--url", dav_server.url + "different/", error="provider")
    assert not dav_server.requests


def test_missing_secret_never_falls_back_to_global(cli, vault, dav_server):
    from _lib import secrets

    secrets.delete("caldav", "explicit")
    write(vault / NOTE, "Manual\n")
    cli(*REFRESH, "--profile", "explicit", error="auth")
    assert not dav_server.requests and (vault / NOTE).read_bytes() == b"Manual\n"


def test_malformed_markers_preserve_note_and_state(cli, vault):
    broken = "## Agenda\n### Events\n<!-- gilberto:agenda broken -->\n"
    write(vault / NOTE, broken)
    cli(*REFRESH, error="provider")
    assert (vault / NOTE).read_text() == broken


@pytest.mark.parametrize("args", [("--timezone", "Unknown/Invalid"), ("--date", "2026-02-31")])
def test_invalid_day_rejected_before_read(cli, dav_server, args):
    cli("--refresh", *args, error="provider")
    assert not dav_server.requests


def test_installed_refresh_defaults_to_local_today(vault, dav_server, tmp_path):
    core = tmp_path / "installed/core/skills"
    for name in ("_lib", AGENDA, "mechanic-vault-new"):
        shutil.copytree(CORE / name, core / name, ignore=shutil.ignore_patterns("tests", "__pycache__"))
    skill = tmp_path / "installed/connector/skills" / SKILL.name
    shutil.copytree(SKILL, skill, ignore=shutil.ignore_patterns("tests", "__pycache__"))
    tz = "Pacific/Kiritimati"
    today = datetime.now(ZoneInfo(tz))
    dav_server.responses = [(207, FULL.replace("20261212T080000Z", today.strftime("%Y%m%dT090000")))]
    result = subprocess.run(
        [sys.executable, str(skill / "script.py"), "--refresh"], cwd=vault,
        env={**os.environ, "GILBERTO_CORE_SKILLS": str(core), "TZ": tz, "PYTHONPATH": ""},
        capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=10,
    )
    assert result.returncode == 0, result.stderr
    item, = json.loads(result.stdout)["items"]
    assert today.date().isoformat() in item["markdown"]
    assert "09:00–09:30 Meeting" in (vault / today.strftime("journey/%Y/%m/%Y-%m-%d.md")).read_text()
