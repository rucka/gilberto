import json
from datetime import date

from ri_helpers import END, START, tree

TODAY = date.today().isoformat()
NOTE = "intelligence/t/t.md"


def _vault(tmp_path, note):
    root = tmp_path / "bytes-vault"
    for d in ("me", "pulse", "projects", "intelligence", "journey", "network"):
        (root / d).mkdir(parents=True)
    (root / "intelligence/t/s").mkdir(parents=True)
    (root / "intelligence/t/s/e.md").write_text("x\n")
    (root / NOTE).write_bytes(note)
    return root


def test_r01_non_utf8_note_error_json_nothing_written(refresh, tmp_path):
    root = _vault(tmp_path, b"---\ntype: x\n---\n\ncaf\xe9\n")
    before = tree(root)
    code, out, _ = refresh(root=root)
    assert code == 1 and out["status"] == "error" and out["written"] == []
    assert len(out["errors"]) == 1 and NOTE in json.dumps(out["errors"][0])
    assert tree(root) == before


def test_r01_utf8_non_ascii_note_still_updated(refresh, tmp_path):
    root = _vault(tmp_path, "---\ntype: x\n---\n\ncafé\n".encode())
    code, out, _ = refresh(root=root)
    assert code == 0 and NOTE in out["written"]
    assert "café\n".encode() in (root / NOTE).read_bytes()


def test_r02_crlf_note_bytes_outside_block_preserved(refresh, tmp_path):
    old = f'---\r\ntype: x\r\nupdated: "2020-01-01"\r\n---\r\n\r\nuser\r\n{START}\r\nstale\r\n{END}\r\ntail\r\n'
    root = _vault(tmp_path, old.encode())
    code, out, _ = refresh(root=root)
    assert code == 0 and NOTE in out["written"]
    data = (root / NOTE).read_bytes()
    pre, post = data[: data.index(START.encode())], data[data.index(END.encode()) + len(END) :]
    assert pre == f'---\r\ntype: x\r\nupdated: "{TODAY}"\r\n---\r\n\r\nuser\r\n'.encode()
    assert post == b"\r\ntail\r\n"


def _block(data):
    a, b = data.index(START.encode()), data.index(END.encode()) + len(END)
    return data[:a], data[a:b], data[b:]


def _lf_outside_block_is_crlf(pre, post):
    outside = pre + post
    return outside.count(b"\n") == outside.count(b"\r\n")


def _block_one_style(block):
    return block.count(b"\r\n") in (0, block.count(b"\n"))


def _to_crlf(path):
    path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))


def test_r02_crlf_notes_with_current_block_idempotent(refresh, tmp_path):
    root = _vault(tmp_path, b"---\ntype: x\n---\n\nuser\n")
    code, out, _ = refresh(root=root)
    assert code == 0
    pillar = "intelligence/intelligence.md"
    for rel in (NOTE, pillar):
        _to_crlf(root / rel)
    before = tree(root)
    for _ in range(2):
        code, out, _ = refresh(root=root)
        assert code == 0 and out["written"] == []
        assert NOTE in out["skipped"] and pillar in out["skipped"]
        assert tree(root) == before


def test_r02_crlf_note_without_block_and_updated_append_seam(refresh, tmp_path):
    root = _vault(tmp_path, b"---\r\ntype: x\r\n---\r\n\r\nuser\r\n")
    code, out, _ = refresh(root=root)
    assert code == 0 and NOTE in out["written"]
    pre, block, post = _block((root / NOTE).read_bytes())
    assert pre == f'---\r\ntype: x\r\nupdated: "{TODAY}"\r\n---\r\n\r\nuser\r\n\r\n'.encode()
    assert post == b"\r\n"
    assert b"[[intelligence/t/s/e|e]]" in block and _block_one_style(block)
    assert _lf_outside_block_is_crlf(pre, post)
    after = (root / NOTE).read_bytes()
    code, out, _ = refresh(root=root)
    assert code == 0 and NOTE in out["skipped"] and (root / NOTE).read_bytes() == after


def test_r02_crlf_note_missing_updated_stale_block_frontmatter_crlf(refresh, tmp_path):
    old = f"---\r\ntype: x\r\n---\r\n\r\nuser\r\n{START}\r\nstale\r\n{END}\r\ntail\r\n"
    root = _vault(tmp_path, old.encode())
    code, out, _ = refresh(root=root)
    assert code == 0 and NOTE in out["written"]
    pre, block, post = _block((root / NOTE).read_bytes())
    assert pre == f'---\r\ntype: x\r\nupdated: "{TODAY}"\r\n---\r\n\r\nuser\r\n'.encode()
    assert post == b"\r\ntail\r\n"
    assert b"stale" not in block and _block_one_style(block)
    assert _lf_outside_block_is_crlf(pre, post)
