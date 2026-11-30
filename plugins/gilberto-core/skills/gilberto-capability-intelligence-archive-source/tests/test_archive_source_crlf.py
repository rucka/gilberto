from as_helpers import ENTITY, args, original, put, tree

REL = "intelligence/health/acme/e1.md"


def err(out):
    return out["errors"][0]["code"]


def crlf(asvault):
    put(asvault, REL, ENTITY.replace("\n", "\r\n").encode())
    return asvault / REL


def test_crlf_different_original_conflicts(asource, asvault):
    e = crlf(asvault)
    assert asource(*args(ref="https://a.example"))[0] == 0
    before = tree(asvault)
    code, out, _ = asource(*args(ref="https://b.example"))
    assert code == 1 and err(out) == "CONFLICT" and out["errors"][0].get("original") == "https://a.example"
    assert tree(asvault) == before
    assert original(e) == "https://a.example"


def test_crlf_same_ref_rerun_skipped(asource, asvault):
    crlf(asvault)
    assert asource(*args(ref="https://a.example"))[0] == 0
    before = tree(asvault)
    code, out, err_ = asource(*args(ref="https://a.example"))
    assert code == 0 and out["status"] == "skipped" and not out["written"]
    assert "skipped (idempotent)" in err_
    assert tree(asvault) == before


def test_crlf_file_mode_rerun_skipped_then_ref_conflicts(asource, asvault):
    crlf(asvault)
    src = put(asvault, "_ingest/doc.pdf", b"%PDF-1.4 a")
    assert asource(*args(file=str(src)))[0] == 0
    before = tree(asvault)
    code, out, _ = asource(*args(file=str(src)))
    assert code == 0 and out["status"] == "skipped" and not out["written"]
    assert tree(asvault) == before
    code, out, _ = asource(*args(ref="https://b.example"))
    assert code == 1 and err(out) == "CONFLICT" and tree(asvault) == before


def test_lf_control_conflict_and_skip(asource, asvault):
    assert asource(*args(ref="https://a.example"))[0] == 0
    before = tree(asvault)
    assert asource(*args(ref="https://a.example"))[1]["status"] == "skipped"
    code, out, _ = asource(*args(ref="https://b.example"))
    assert code == 1 and err(out) == "CONFLICT" and tree(asvault) == before
