from ri_helpers import END, START, put


def block(root, rel):
    text = (root / rel).read_text()
    return text[text.index(START) : text.index(END) + len(END)]


def test_topic_block_promoted_link(refresh, ivault):
    code, out, _ = refresh(root=ivault)
    assert code == 0
    b = block(ivault, "intelligence/health/health.md")
    assert "- [[intelligence/health/beta/p/p|p]]" in b
    assert "- [[intelligence/health/acme/e1|e1]]" in b  # flat control unchanged
    assert "[[intelligence/health/beta/p|p]]" not in b


def test_uncategorized_promoted_link(refresh, ivault):
    put(ivault, "intelligence/_uncategorized/src/q/q.md")
    refresh(root=ivault)
    b = block(ivault, "intelligence/intelligence.md")
    assert "- [[intelligence/_uncategorized/src/q/q|q]]" in b
    assert "- [[intelligence/_uncategorized/src/u1|u1]]" in b


def test_split_source_note_and_bucket_links(refresh, svault):
    put(svault, "intelligence/small/s/c/c.md")
    put(svault, "intelligence/big/tg/2026-01-03-a/2026-01-03-a.md")
    refresh(root=svault)
    assert "- [[intelligence/small/s/c/c|c]]" in block(svault, "intelligence/small/small.md")
    notes = "".join(p.read_text() for p in (svault / "intelligence/big/tg").rglob("*.md"))
    assert "[[intelligence/big/tg/2026-01-03-a/2026-01-03-a|2026-01-03-a]]" in notes
    assert "[[intelligence/big/tg/2026-01-03-a|2026-01-03-a]]" not in notes
    assert "[[intelligence/big/tg/2026-01-01-a|2026-01-01-a]]" in notes


def test_flat_wins_when_both_exist(refresh, ivault):
    put(ivault, "intelligence/health/acme/e1/e1.md")
    refresh(root=ivault)
    assert "- [[intelligence/health/acme/e1|e1]]" in block(ivault, "intelligence/health/health.md")


def test_rerun_idempotent(refresh, ivault):
    refresh(root=ivault)
    code, out, err = refresh(root=ivault)
    assert code == 0 and out["written"] == [] and "skipped (idempotent)" in err
