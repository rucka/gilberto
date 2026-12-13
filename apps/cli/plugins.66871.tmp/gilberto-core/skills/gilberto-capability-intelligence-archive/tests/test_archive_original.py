import json

from archive_helpers import FM, args


def _link(avault, value):
    p = avault / "intelligence/health/acme/e1.md"
    p.write_text(p.read_text().replace("\n---\n", f"\noriginal: {json.dumps(value)}\n---\n", 1))
    return p


def test_original_is_volatile(archive, avault):
    assert archive(*args())[0] == 0
    p = _link(avault, "[[intelligence/health/acme/_sources/e1.pdf]]")
    before = p.read_bytes()
    code, out, err = archive(*args())
    assert code == 0 and out["status"] == "skipped" and out["skipped"] and not out["written"]
    assert "skipped (idempotent)" in err
    assert p.read_bytes() == before


def test_other_key_still_conflicts(archive, avault):
    assert archive(*args())[0] == 0
    _link(avault, "https://x.test")
    code, out, _ = archive(*args(frontmatter=json.dumps({**FM, "extra": "y"})))
    assert code == 1 and out["errors"][0]["code"] == "CONFLICT"
