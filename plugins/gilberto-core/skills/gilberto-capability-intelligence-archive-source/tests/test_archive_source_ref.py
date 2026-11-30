import pytest

from as_helpers import ENTITY, args, original, put, tree


def err(out):
    return out["errors"][0]["code"]


def test_ref_url(asource, asvault):
    code, out, _ = asource(*args(ref="https://example.com/a?b=1"))
    e = asvault / "intelligence/health/acme/e1.md"
    assert code == 0 and out["status"] == "ok" and out["written"] == ["intelligence/health/acme/e1.md"]
    assert original(e) == "https://example.com/a?b=1"
    assert not (asvault / "intelligence/health/acme/_sources").exists()


def test_ref_abs_media_path_never_touched(asource, asvault):
    code, _, _ = asource(*args(ref="/nonexistent/video.mp4"))
    assert code == 0 and original(asvault / "intelligence/health/acme/e1.md") == "/nonexistent/video.mp4"


def test_media_file_is_ref(asource, asvault, tmp_path):
    for ext in ("mp4", "MOV", "mkv", "webm", "m4a", "mp3", "wav"):
        put(asvault, f"intelligence/health/acme/m-{ext.lower()}.md")
        code, out, _ = asource(*args(entity=f"m-{ext.lower()}", file=f"/nonexistent/clip.{ext}"))
        assert code == 0, ext
        assert original(asvault / f"intelligence/health/acme/m-{ext.lower()}.md") == f"/nonexistent/clip.{ext}"
    assert not (asvault / "intelligence/health/acme/_sources").exists()


def test_media_file_inside_vault_not_copied(asource, asvault):
    f = put(asvault, "intelligence/health/acme/clip.mp4", b"\x00\x01")
    assert asource(*args(file=str(f)))[0] == 0
    assert original(asvault / "intelligence/health/acme/e1.md") == str(f)
    assert not (asvault / "intelligence/health/acme/_sources").exists()


def test_promoted_entity(asource, asvault):
    code, out, _ = asource(*args(entity="p", ref="https://example.com"))
    assert code == 0 and out["written"] == ["intelligence/health/acme/p/p.md"]
    assert original(asvault / "intelligence/health/acme/p/p.md") == "https://example.com"


def test_uncategorized_topic(asource, asvault):
    code, _, _ = asource(*args(topic="_uncategorized", entity="u", ref="https://example.com"))
    assert code == 0 and original(asvault / "intelligence/_uncategorized/acme/u.md")


def test_only_original_and_updated_change(asource, asvault):
    e = asvault / "intelligence/health/acme/e1.md"
    assert asource(*args(ref="https://example.com"))[0] == 0
    lines = e.read_text().splitlines()
    old = ENTITY.splitlines()
    new_only = [l for l in lines if l not in old]
    assert len(new_only) == 2 and any(l.startswith("original:") for l in new_only) and any(l.startswith("updated:") for l in new_only)
    assert e.read_text().endswith("\n---\n\n# E\n\nbody\n")
    assert 'created: "2026-01-01"' in lines and 'tags: ["a"]' in lines


def test_rerun_idempotent(asource, asvault):
    asource(*args(ref="https://example.com"))
    before = tree(asvault)
    code, out, err_ = asource(*args(ref="https://example.com"))
    assert code == 0 and out["status"] == "skipped" and out["skipped"] and not out["written"]
    assert "skipped (idempotent)" in err_
    assert tree(asvault) == before


def test_different_original_conflicts(asource, asvault):
    asource(*args(ref="https://example.com"))
    before = tree(asvault)
    code, out, _ = asource(*args(ref="https://other.example.com"))
    assert code == 1 and err(out) == "CONFLICT" and tree(asvault) == before


def test_entity_not_found(asource, asvault):
    before = tree(asvault)
    code, out, _ = asource(*args(entity="nope", ref="https://example.com"))
    assert code == 1 and err(out) == "ENTITY_NOT_FOUND" and tree(asvault) == before


@pytest.mark.parametrize(
    "over",
    [
        {},
        {"ref": "https://example.com", "file": "/x/y.pdf"},
        {"ref": "ftp://example.com/a"},
        {"ref": "relative/video.mp4"},
        {"ref": "https://user:pw@example.com"},
        {"ref": ""},
        {"topic": None, "ref": "https://example.com"},
        {"source": None, "ref": "https://example.com"},
        {"entity": None, "ref": "https://example.com"},
    ],
)
def test_invalid_args(asource, asvault, over):
    before = tree(asvault)
    code, out, _ = asource(*args(**over))
    assert code == 1 and err(out) == "INVALID_ARGS" and tree(asvault) == before


@pytest.mark.parametrize("over", [{"topic": "Bad"}, {"source": "a/b"}, {"entity": "../x"}, {"topic": "_other"}, {"entity": "A"}])
def test_invalid_slug(asource, asvault, over):
    code, out, _ = asource(*args(ref="https://example.com", **over))
    assert code == 1 and err(out) == "INVALID_SLUG"
