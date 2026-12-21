import json
import os

import pytest

WIN = "2026-03-05"


def test_window_passes_window_and_composes_revision_ids(fetch, utility):
    path = utility("utility-syn-read", items=[{"id": "a", "markdown": "# A", "revision": "r2", "url": "https://x/a"}, {"id": "b", "markdown": "# B"}])
    code, out, _ = fetch(f"--window={WIN}", "--provider=syn", "--profile=work", env={"GILBERTO_UTILITY_PATH": path})
    assert code == 0 and [(i["id"], i.get("url")) for i in out["items"]] == [("a@r2", "https://x/a"), ("b", None)]
    assert out["items"][0]["markdown"].endswith("# A")
    assert utility.args("utility-syn-read") == [f"--window={WIN}", "--profile=work"]


def test_window_bounds_are_passed_to_the_reader(fetch, utility):
    path = utility("utility-syn-read", items=[])
    s, e = "2026-03-04T23:00:00Z", "2026-03-05T23:00:00Z"
    code, out, _ = fetch(f"--window={WIN}", f"--window-start={s}", f"--window-end={e}", "--provider=syn", "--profile=work", env={"GILBERTO_UTILITY_PATH": path})
    assert code == 0
    assert utility.args("utility-syn-read") == [f"--window={WIN}", f"--window-start={s}", f"--window-end={e}", "--profile=work"]


@pytest.mark.parametrize("extra", [["--window-start=2026-03-04T23:00:00Z"], ["--window-start=x", "--window-end=y"], ["--window-start=2026-03-06T00:00:00Z", "--window-end=2026-03-05T00:00:00Z"]])
def test_window_bounds_must_be_a_valid_pair(fetch, extra):
    code, out, _ = fetch(f"--window={WIN}", *extra, "--provider=syn")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"


def test_window_writes_nothing(fetch, utility):
    path = utility("utility-syn-read", items=[{"id": "a", "markdown": "# A"}])
    code, out, _ = fetch(f"--window={WIN}", "--provider=syn", "--profile=work", env={"GILBERTO_UTILITY_PATH": path})
    assert code == 0 and out["written"] == []
    assert not any(n for _, _, fs in os.walk(fetch.root) for n in fs)


def test_window_unsupported_utility_is_typed(fetch, utility):
    path = utility("utility-syn-read", code=1, stdout=json.dumps({"errors": [{"code": "WINDOW_UNSUPPORTED"}]}))
    code, out, _ = fetch(f"--window={WIN}", "--provider=syn", "--profile=work", env={"GILBERTO_UTILITY_PATH": path})
    assert code == 1 and out["errors"][0]["code"] == "WINDOW_UNSUPPORTED"


def test_window_fallback_only_is_unsupported(fetch):
    d = fetch.root / "anatomy/integrations/syn"
    d.mkdir(parents=True)
    (d / "work.md").write_text("---\nprovider: syn\nprofile: work\nfallback: mcp\n---\n")
    code, out, _ = fetch(f"--window={WIN}", "--provider=syn", "--profile=work")
    assert code == 1 and out["errors"][0]["code"] == "WINDOW_UNSUPPORTED"


def test_window_bad_args(fetch):
    assert fetch("--window=nope", "--provider=syn")[1]["errors"][0]["code"] == "INVALID_ARGS"
    assert fetch(f"--window={WIN}")[1]["errors"][0]["code"] == "INVALID_ARGS"
    assert fetch(f"--window={WIN}", "--provider=Bad/x")[1]["errors"][0]["code"] == "INVALID_ARGS"


def test_default_mode_unchanged_url_arg(fetch, utility, source):
    path = utility("utility-syn-read", items=[])
    source("p", "c", '```yaml\n"https://x/y":\n  provider: syn\n  profile: work\n```\n')
    fetch("--pillar=p", env={"GILBERTO_UTILITY_PATH": path})
    assert utility.args("utility-syn-read") == ["--url=https://x/y", "--profile=work"]
