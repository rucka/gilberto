import pytest

from _lib import external_sources as ex
from _lib.result import MechanicError

I = lambda id_, url=None: {"id": id_, "markdown": "# T " + id_, **({"url": url} if url else {})}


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
