from ri_helpers import put, tree

ADDED = (
    "intelligence/health/acme/_sources/e1.md",
    "intelligence/health/acme/_sources/e1.pdf",
    "intelligence/health/acme/_sources/p.md",
    "intelligence/health/acme/_sources/_sources.md",
    "intelligence/health/beta/_sources/only.md",
)


def test_sources_dir_never_indexed(refresh, ivault):
    assert refresh()[0] == 0
    base = tree(ivault)
    for rel in ADDED:
        put(ivault, rel, "orig\n")
    code, out, _ = refresh()
    after = tree(ivault)
    assert code == 0 and out["status"] != "error"
    assert {k: v for k, v in after.items() if "_sources" not in k} == base
    assert not (ivault / "intelligence/health/beta/beta.md").exists() or "_sources" not in (ivault / "intelligence/health/beta/beta.md").read_text()
