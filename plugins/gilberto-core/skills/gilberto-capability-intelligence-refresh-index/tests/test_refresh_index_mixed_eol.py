from datetime import date

from ri_helpers import END, START, tree

TODAY = date.today().isoformat()
NOTE = "intelligence/t/t.md"


def _vault(tmp_path, note):
    root = tmp_path / "mixed-vault"
    for d in ("me", "pulse", "projects", "intelligence", "journey", "network"):
        (root / d).mkdir(parents=True)
    (root / "intelligence/t/s").mkdir(parents=True)
    (root / "intelligence/t/s/e.md").write_text("x\n")
    (root / NOTE).write_bytes(note)
    return root


def _split(data):
    a, b = data.index(START.encode()), data.index(END.encode()) + len(END)
    return data[:a], data[a:b], data[b:]


def test_r02_mixed_note_without_block_lf_outside_bytes_kept(refresh, tmp_path):
    old = b'---\ntype: x\nupdated: "2020-01-01"\n---\n\nuser lf\nwin\r\n'
    root = _vault(tmp_path, old)
    code, out, _ = refresh(root=root)
    assert code == 0 and NOTE in out["written"]
    pre, block, _post = _split((root / NOTE).read_bytes())
    head = f'---\ntype: x\nupdated: "{TODAY}"\n---\n\nuser lf\nwin\r\n'.encode()
    assert pre.startswith(head)
    assert b"[[intelligence/t/s/e|e]]" in block


def test_r02_mixed_note_stale_block_lf_outside_bytes_kept(refresh, tmp_path):
    old = f'---\ntype: x\nupdated: "2020-01-01"\n---\n\nuser lf\n{START}\nstale\n{END}\ntail\r\n'
    root = _vault(tmp_path, old.encode())
    code, out, _ = refresh(root=root)
    assert code == 0 and NOTE in out["written"]
    pre, block, post = _split((root / NOTE).read_bytes())
    assert pre == f'---\ntype: x\nupdated: "{TODAY}"\n---\n\nuser lf\n'.encode()
    assert post == b"\ntail\r\n"
    assert b"stale" not in block


def test_r02_mixed_crlf_frontmatter_lf_body_each_terminator_kept(refresh, tmp_path):
    old = f'---\r\ntype: x\r\nupdated: "2020-01-01"\r\n---\r\n\r\nuser lf\n{START}\nstale\n{END}\ntail\n'
    root = _vault(tmp_path, old.encode())
    code, out, _ = refresh(root=root)
    assert code == 0 and NOTE in out["written"]
    pre, _block, post = _split((root / NOTE).read_bytes())
    assert pre == f'---\r\ntype: x\r\nupdated: "{TODAY}"\r\n---\r\n\r\nuser lf\n'.encode()
    assert post == b"\ntail\n"


def test_r02_mixed_note_with_current_block_idempotent(refresh, tmp_path):
    root = _vault(tmp_path, b"---\ntype: x\n---\n\nuser lf\n")
    code, _out, _ = refresh(root=root)
    assert code == 0
    with open(root / NOTE, "ab") as f:
        f.write(b"win\r\n")
    before = tree(root)
    code, out, _ = refresh(root=root)
    assert code == 0 and out["written"] == [] and NOTE in out["skipped"]
    assert tree(root) == before


def test_r02_mixed_lf_frontmatter_without_updated_added_line_lf(refresh, tmp_path):
    root = _vault(tmp_path, b"---\ntype: x\n---\n\nuser lf\nwin\r\n")
    code, out, _ = refresh(root=root)
    assert code == 0 and NOTE in out["written"]
    pre, _block, _post = _split((root / NOTE).read_bytes())
    head = f'---\ntype: x\nupdated: "{TODAY}"\n---\n\nuser lf\nwin\r\n'.encode()
    assert pre.startswith(head)


def test_r02_mixed_crlf_frontmatter_without_updated_added_line_crlf(refresh, tmp_path):
    root = _vault(tmp_path, b"---\r\ntype: x\r\n---\r\n\r\nuser lf\n")
    code, out, _ = refresh(root=root)
    assert code == 0 and NOTE in out["written"]
    pre, _block, _post = _split((root / NOTE).read_bytes())
    head = f'---\r\ntype: x\r\nupdated: "{TODAY}"\r\n---\r\n\r\nuser lf\n'.encode()
    assert pre.startswith(head)
