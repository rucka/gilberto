import pytest

from _lib import external_sources as ex
from _lib.result import MechanicError

I = lambda id_, url=None: {"id": id_, "markdown": "# T " + id_, **({"url": url} if url else {})}


@pytest.mark.parametrize("date, start, end", [
    ("2026-12-21", "2026-12-20T23:00:00Z", "2026-12-21T23:00:00Z"),
    ("2026-03-29", "2026-03-28T23:00:00Z", "2026-03-29T22:00:00Z"),
    ("2026-10-25", "2026-10-24T22:00:00Z", "2026-10-25T23:00:00Z"),
])
def test_day_bounds_use_vault_zone_half_open_across_dst(date, start, end):
    assert ex.day_bounds(date, {"GILBERTO_TIMEZONE": "Europe/Rome"}) == (start, end)


def test_day_bounds_default_is_system_local_zone(monkeypatch):
    import time
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    try:
        assert ex.day_bounds("2026-12-21", {}) == ("2026-12-21T05:00:00Z", "2026-12-22T05:00:00Z")
    finally:
        monkeypatch.undo()
        time.tzset()


def test_invalid_zone_is_typed():
    with pytest.raises(MechanicError) as e:
        ex.day_bounds("2026-12-21", {"GILBERTO_TIMEZONE": "Mars/Base"})
    assert e.value.code == "INVALID_TIMEZONE"


@pytest.mark.parametrize("title", ["<!<!---- x", "a --> b", "<!-<!-- -- x", "--<!---> y"])
def test_default_analysis_survives_nested_comment_markers(title):
    items = [{"id": "a", "markdown": "# " + title, "url": "https://x/a"}]
    block = ex.validate_block(ex.default_analysis(items, {"a": "new"}), items)
    assert "<!--" not in block and "-->" not in block


def test_default_analysis_titles_skip_the_original_link_line():
    md = "---\ntype: x\n---\n[Open in Notion](https://x/a)\n\n**Launch plan**\n\n    • point\n"
    block = ex.default_analysis([{"id": "a", "markdown": md, "url": "https://x/a"}], {"a": "new"})
    assert "- [Launch plan](https://x/a) (new)" in block and "[[Open" not in block


def test_default_analysis_untitled_page_uses_link_text_not_nested_link():
    md = "---\ntype: x\n---\n[Open in Notion](https://x/a)\n"
    block = ex.default_analysis([{"id": "a", "markdown": md, "url": "https://x/a"}], {"a": "new"})
    assert "- [Open in Notion](https://x/a) (new)" in block and "[[Open" not in block


def test_classify_new_edited_unchanged():
    items = [I("a@1"), I("b@2"), I("c@1")]
    assert ex.classify(items, ["a@1", "b@1"]) == {"a@1": "unchanged", "b@2": "edited", "c@1": "new"}


def test_validate_block_requires_sections_links_and_no_markers():
    items = [I("a", "https://x/a")]
    ok = "**Happened** https://x/a\n**Decided** -\n**Open** -"
    assert ex.validate_block(ok, items) == ok
    for bad in ("", None, "**Happened** https://x/a", ok.replace("https://x/a", ""), ok + "<!-- x -->"):
        with pytest.raises(MechanicError) as e:
            ex.validate_block(bad, items)
        assert e.value.code == "SKILL_OUTPUT_INVALID"


def test_render_parse_roundtrip_and_eol():
    blocks = {"b": "**Happened** x\n\ny", "a": "z"}
    text = ex.render(blocks)
    assert text.index("id=a") < text.index("id=b") and ex.parse_blocks(text) == blocks
    assert "\r\n" in ex.render(blocks, "\r\n") and ex.parse_blocks(ex.render(blocks, "\r\n")) == blocks


def test_default_analysis_strips_comment_markers_from_title():
    items = [{"id": "a", "markdown": "# x <!-- y --> z", "url": "https://x/a"}]
    ex.validate_block(ex.default_analysis(items, {"a": "new"}), items)


def test_default_analysis_passes_own_validation():
    items = [I("a@1", "https://x/a")]
    ex.validate_block(ex.default_analysis(items, {"a@1": "new"}), items)
