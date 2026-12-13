import json

from cap_helpers import SAMPLE, transcript, turn


def put_cursor(root, data):
    (root / "journey" / ".capture.json").write_text(json.dumps(data))


def test_extracts_text_blocks_only(capture, tpath):
    code, out, err = capture("read", tpath)
    assert code == 0 and out["status"] == "ok"
    assert out["text"] == "user: hello there\nassistant: hi!"
    assert out["to"] == 5 and out["truncated"] is False
    assert "line 4" in err  # malformed line logged


def test_session_from_session_id_else_basename(capture, tmp_path):
    p = transcript(tmp_path / "abc.jsonl", [turn("user", "x")])
    assert capture("read", p)[1]["session"] == "abc"
    assert capture("read", transcript(tmp_path / "abc.jsonl", [turn("user", "x", sessionId="S9")]))[1]["session"] == "S9"


def test_resumes_after_cursor(capture, cap_vault, tpath):
    put_cursor(cap_vault, {"sess-1": 1})
    _, out, _ = capture("read", tpath)
    assert out["text"] == "assistant: hi!" and out["to"] == 5


def test_no_new_lines_idempotent(capture, cap_vault, tpath):
    put_cursor(cap_vault, {"sess-1": 5})
    code, out, _ = capture("read", tpath)
    assert code == 0 and out["status"] == "skipped" and out["skipped"] == ["idempotent"]


def test_transcript_shorter_than_cursor_restarts(capture, cap_vault, tpath):
    put_cursor(cap_vault, {"sess-1": 99})
    _, out, _ = capture("read", tpath)
    assert out["status"] == "ok" and out["text"].startswith("user: hello there")


def test_no_arg_skipped(capture, cap_vault, tree):
    before = tree(cap_vault)
    code, out, _ = capture("read")
    assert code == 0 and out["status"] == "skipped" and out["skipped"] == ["no transcript"]
    assert tree(cap_vault) == before


def test_missing_or_non_regular_not_found(capture, tmp_path):
    for p in (tmp_path / "nope.jsonl", tmp_path):
        code, out, _ = capture("read", str(p))
        assert code == 1 and out["errors"][0]["code"] == "NOT_FOUND"


def test_cap_keeps_newest(capture, tmp_path):
    p = transcript(tmp_path / "big.jsonl", [turn("user", "A" * 80000), turn("user", "B" * 80000)])
    _, out, _ = capture("read", p)
    assert out["truncated"] is True and len(out["text"]) == 100000 and out["text"].endswith("B" * 80000)


def test_string_content_and_nothing_to_keep(capture, tmp_path):
    p = transcript(tmp_path / "n.jsonl", [turn("user", [{"type": "tool_result", "content": "z"}])])
    _, out, _ = capture("read", p)
    assert out["status"] == "ok" and out["text"] == "" and out["to"] == 1


def test_transcript_untouched(capture, tpath):
    from pathlib import Path
    before = Path(tpath).read_bytes()
    capture("read", tpath)
    assert Path(tpath).read_bytes() == before
