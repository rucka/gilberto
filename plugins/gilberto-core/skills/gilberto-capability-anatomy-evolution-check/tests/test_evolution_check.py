import json
import os
import subprocess
import sys

from evo_helpers import SCRIPT, ent, note_rel, put

START, END = "<!-- gilberto:evolve -->", "<!-- /gilberto:evolve -->"
N10 = note_rel(10)
D = "--date=2026-07-10"


def seed_tags(root, tag="ai", count=3, folder="_uncategorized"):
    for i in range(count):
        put(root, f"intelligence/{folder}/s/e{i}.md", ent([tag, "other"] if i else [tag]))


def seed_urls(root, host="blog.example.com", count=3, topics=("news",), scheme="https"):
    for i in range(count):
        t = topics[i % len(topics)]
        put(root, f"intelligence/{t}/ingest/u{i}.md", ent(original=f"{scheme}://{host}/p/{i}"))


def seed_flat(root, pillar="pulse", count=3):
    for i in range(count):
        put(root, f"{pillar}/item{i}.pdf")
        put(root, f"{pillar}/item{i}.pdf.ingest.json", "{}")


def note(root, day=10):
    return (root / note_rel(day)).read_text()


def block(text):
    return text[text.index(START) : text.index(END) + len(END)]


def tick(root, day, kind, key, which):
    p = root / note_rel(day)
    lines = p.read_text().split("\n")
    for i, l in enumerate(lines):
        if l.startswith(f"- {kind} `{key}`"):
            lines[i + (1 if which == "accept" else 2)] = lines[i + (1 if which == "accept" else 2)].replace("[ ]", "[x]")
    p.write_text("\n".join(lines))


def test_topic_proposal_args_and_threshold(evo_vault, evolve):
    seed_tags(evo_vault, "ai", 3)
    seed_tags(evo_vault, "few", 2, folder="x")  # not uncategorized: ignored
    put(evo_vault, "intelligence/_uncategorized/s/f1.md", ent(["few"]))
    put(evo_vault, "intelligence/_uncategorized/s/f2.md", ent(["Bad Slug"] * 1))
    code, out, _ = evolve(D)
    assert code == 0 and out["proposals"] == [{"kind": "topic", "key": "ai", "count": 3}]
    b = block(note(evo_vault))
    assert '- topic `ai` — 3 <!-- gilberto:evolve-item {"seed":"intelligence","slug":"ai"} -->\n  - [ ] accept\n  - [ ] reject' in b


def test_registered_topic_not_proposed(evo_vault, evolve):
    seed_tags(evo_vault, "news", 3)
    seed_tags(evo_vault, "other", 0)
    _, out, _ = evolve(D)
    assert out["proposals"] == []
    assert "_no evolution proposals_" in note(evo_vault)


def test_source_proposal_and_most_frequent_topic(evo_vault, evolve):
    put(evo_vault, "anatomy/topics.md", note_topics := (evo_vault / "anatomy/topics.md").read_text() + "| tech | t |\n")
    seed_urls(evo_vault, count=4, topics=("tech", "news", "tech", "tech"))
    _, out, _ = evolve(D)
    assert out["proposals"] == [{"kind": "source", "key": "https://blog.example.com", "count": 4}]
    args = {"cadence": "weekly", "target-pillar": "intelligence", "target-topic": "tech", "type": "http", "url": "https://blog.example.com"}
    assert json.dumps(args, sort_keys=True, separators=(",", ":")) in note(evo_vault)


def test_source_registered_host_or_no_topic_not_proposed(evo_vault, evolve):
    seed_urls(evo_vault, host="a.com")
    put(evo_vault, "anatomy/playbooks/intelligence/sources/core.md", '```yaml\n"https://A.com/feed":\n  type: rss\n```\n')
    seed_urls(evo_vault, host="b.com", topics=("unregistered",))
    _, out, err = evolve(D)
    assert out["proposals"] == [] and "no registered topic for host b.com" in err


def test_playbook_proposal(evo_vault, evolve):
    seed_flat(evo_vault, "pulse", 3)
    seed_flat(evo_vault, "network", 2)
    seed_flat(evo_vault, "intelligence", 5)  # playbook resolves
    _, out, _ = evolve(D)
    assert out["proposals"] == [{"kind": "playbook", "key": "pulse", "count": 3}]
    fm = {"dispatch_to": ["gilberto-capability-pulse-archive"], "silence_learned": [], "triggers": [{"event": "pulse-ingested"}]}
    args = {"domain": "structure", "event": "pulse-ingested", "frontmatter": fm, "mode": "core"}
    assert json.dumps(args, sort_keys=True, separators=(",", ":")) in note(evo_vault)


def test_threshold_from_preferences(evo_vault, evolve):
    seed_tags(evo_vault, "ai", 2)
    assert evolve(D)[1]["proposals"] == []
    p = evo_vault / "anatomy/preferences.md"
    p.write_text(p.read_text().replace("frequency: 3", "frequency: 2"))
    assert evolve(D)[1]["proposals"] == [{"kind": "topic", "key": "ai", "count": 2}]


def test_block_inside_summary_and_bytes_stable(evo_vault, evolve):
    seed_tags(evo_vault)
    before = note(evo_vault)
    _, out, _ = evolve(D)
    after = note(evo_vault)
    assert out["written"] == [N10]
    assert after.index("reflect text") < after.index(START) < after.index("## Tasks")
    assert after.startswith(before.split("## Summary")[0].replace("updated: '2026-07-10'", 'updated: "2026-07-10"'))
    assert after.endswith("## Tasks\n\n- t\n")


def test_summary_missing_appended(evo_vault, evolve):
    put(evo_vault, N10, "---\ncreated: '2026-07-10'\n---\n\n# day\n")
    evolve(D)
    assert note(evo_vault).endswith(f"## Summary\n\n{START}\n### Evolution proposals\n\n_no evolution proposals_\n{END}\n")


def test_idempotent_rerun(evo_vault, evolve):
    seed_tags(evo_vault)
    evolve(D)
    snap = note(evo_vault)
    _, out, err = evolve(D)
    assert out["status"] == "skipped" and out["written"] == [] and out["skipped"] == [N10] and "skipped (idempotent)" in err
    assert note(evo_vault) == snap


def test_accept_runs_mechanic_and_vanishes(evo_vault, evolve):
    seed_tags(evo_vault)
    evolve(D)
    tick(evo_vault, 10, "topic", "ai", "accept")
    _, out, _ = evolve(D)
    assert out["applied"] == [{"kind": "topic", "key": "ai", "outcome": "applied"}] and out["proposals"] == []
    assert "| ai |" in (evo_vault / "anatomy/topics.md").read_text()
    assert (evo_vault / "intelligence/ai/ai.md").exists()
    assert "_no evolution proposals_" in note(evo_vault)


def test_accept_in_older_note_marks_accepted(evo_vault, evolve):
    seed_tags(evo_vault)
    evolve(D)
    put(evo_vault, note_rel(8), note(evo_vault))
    put(evo_vault, N10, "# d\n\n## Summary\n")
    tick(evo_vault, 8, "topic", "ai", "accept")
    _, out, _ = evolve(D)
    assert out["applied"][0]["outcome"] == "applied"
    assert "  - accepted 2026-07-10" in note(evo_vault, 8) and "[x]" not in note(evo_vault, 8)


def test_idempotent_mechanic_counts_as_applied(evo_vault, evolve):
    seed_tags(evo_vault)
    evolve(D)
    put(evo_vault, "anatomy/topics.md", (evo_vault / "anatomy/topics.md").read_text() + "| ai | x |\n")
    tick(evo_vault, 10, "topic", "ai", "accept")
    _, out, _ = evolve(D)
    assert out["applied"][0]["outcome"] == "applied"


def test_lookback_excludes_old_notes(evo_vault, evolve):
    seed_tags(evo_vault)
    evolve(D)
    put(evo_vault, note_rel(2), note(evo_vault))  # 8 days back, lookback 7
    tick(evo_vault, 2, "topic", "ai", "accept")
    _, out, _ = evolve(D)
    assert out["applied"] == [] and "[x] accept" in note(evo_vault, 2)


def test_reject_silences_once(evo_vault, evolve):
    seed_tags(evo_vault)
    evolve(D)
    tick(evo_vault, 10, "topic", "ai", "reject")
    _, out, _ = evolve(D)
    prefs = (evo_vault / "anatomy/preferences.md").read_text()
    assert out["applied"] == [{"kind": "topic", "key": "ai", "outcome": "rejected"}] and out["proposals"] == []
    assert prefs.count("- evolve-reject: topic:ai") == 1
    sil = prefs.split("## Silence")[1].split("## Thresholds")[0]
    assert "- evolve-reject: topic:ai" in sil and "Quiet." in sil
    evolve(D)
    assert (evo_vault / "anatomy/preferences.md").read_text().count("evolve-reject: topic:ai") == 1


def test_reject_in_older_note_rewrites(evo_vault, evolve):
    seed_tags(evo_vault)
    evolve(D)
    put(evo_vault, note_rel(9), note(evo_vault))
    tick(evo_vault, 9, "topic", "ai", "reject")
    evolve(D)
    assert "  - rejected 2026-07-10" in note(evo_vault, 9)
    assert evolve(D)[1]["proposals"] == []


def test_both_ticked_untouched_and_logged(evo_vault, evolve):
    seed_tags(evo_vault)
    evolve(D)
    tick(evo_vault, 10, "topic", "ai", "accept")
    tick(evo_vault, 10, "topic", "ai", "reject")
    _, out, err = evolve(D)
    assert out["applied"] == [] and "ambiguous" in err
    assert "  - [x] accept\n  - [x] reject" in note(evo_vault)


def test_mechanic_error_kept_and_retried(evo_vault, evolve):
    seed_tags(evo_vault, "ai", 3)
    evolve(D)
    p = evo_vault / N10
    p.write_text(p.read_text().replace('"slug":"ai"', '"slug":"anatomy"'))
    tick(evo_vault, 10, "topic", "ai", "accept")
    _, out, _ = evolve(D)
    assert out["applied"] == [{"kind": "topic", "key": "ai", "outcome": "error: RESERVED_NAME"}]
    assert "  - [x] accept — error: RESERVED_NAME\n  - [ ] reject" in note(evo_vault)
    _, out, _ = evolve(D)  # retried; args regenerated from detection, mechanic now succeeds
    assert out["applied"][0]["outcome"] == "applied"


def test_mechanic_missing(evo_vault, evolve, tmp_path):
    seed_tags(evo_vault)
    evolve(D)
    tick(evo_vault, 10, "topic", "ai", "accept")
    _, out, _ = evolve(D, env={"GILBERTO_SKILLS_DIR": str(tmp_path / "none")})
    assert out["applied"][0]["outcome"] == "error: MECHANIC_MISSING"
    assert "— error: MECHANIC_MISSING" in note(evo_vault)


def test_malformed_item_json_invalid_proposal(evo_vault, evolve):
    seed_tags(evo_vault)
    evolve(D)
    p = evo_vault / N10
    p.write_text(p.read_text().replace('{"seed":"intelligence","slug":"ai"}', "{nope"))
    tick(evo_vault, 10, "topic", "ai", "accept")
    item = "- topic `ai` — 3 <!-- gilberto:evolve-item {nope -->\n  - [x] accept\n  - [ ] reject"
    assert item in note(evo_vault)
    _, out, err = evolve(D)
    assert out["applied"] == [] and "INVALID_PROPOSAL" in err and out["status"] == "ok"
    assert item in block(note(evo_vault))


def test_unknown_kind_and_unlisted_keys(evo_vault, evolve):
    seed_tags(evo_vault)
    evolve(D)
    p = evo_vault / N10
    p.write_text(p.read_text().replace("- topic `ai`", "- weird `ai`"))
    tick(evo_vault, 10, "weird", "ai", "accept")
    item = '- weird `ai` — 3 <!-- gilberto:evolve-item {"seed":"intelligence","slug":"ai"} -->\n  - [x] accept\n  - [ ] reject'
    assert item in note(evo_vault)
    _, out, err = evolve(D)
    assert out["applied"] == [] and "INVALID_PROPOSAL" in err
    assert item in block(note(evo_vault))


def test_whitelist_ignores_extra_keys(evo_vault, evolve):
    seed_tags(evo_vault)
    evolve(D)
    p = evo_vault / N10
    p.write_text(p.read_text().replace('{"seed"', '{"evil":"--slug=x","seed"'))
    tick(evo_vault, 10, "topic", "ai", "accept")
    _, out, _ = evolve(D)
    assert out["applied"][0]["outcome"] == "applied" and "| x |" not in (evo_vault / "anatomy/topics.md").read_text()


def test_newest_note_wins_per_id(evo_vault, evolve):
    seed_tags(evo_vault)
    evolve(D)
    put(evo_vault, note_rel(9), note(evo_vault))
    tick(evo_vault, 9, "topic", "ai", "accept")
    tick(evo_vault, 10, "topic", "ai", "reject")
    _, out, _ = evolve(D)
    assert [a["outcome"] for a in out["applied"]] == ["rejected"]
    assert "| ai |" not in (evo_vault / "anatomy/topics.md").read_text()
    assert "[x] accept" in note(evo_vault, 9)


def test_pending_state_preserved_across_regeneration(evo_vault, evolve):
    seed_tags(evo_vault, "ai", 3)
    seed_flat(evo_vault, "pulse", 3)
    evolve(D)
    tick(evo_vault, 10, "topic", "ai", "accept")
    tick(evo_vault, 10, "topic", "ai", "reject")
    evolve(D)
    assert "  - [x] accept\n  - [x] reject" in note(evo_vault)


def test_missing_note_and_errors(evo_vault, evolve):
    code, out, _ = evolve("--date=2026-07-11")
    assert code == 1 and out["errors"][0]["code"] == "NOTE_NOT_FOUND"
    assert evolve("--date=2026-13-40")[1]["errors"][0]["code"] == "INVALID_ARGS"
    assert evolve("--bogus")[1]["errors"][0]["code"] == "INVALID_ARGS"
    (evo_vault / N10).write_bytes(b"\xff\xfe")
    assert evolve(D)[1]["errors"][0]["code"] == "INVALID_ENCODING"


def test_malformed_markers_nothing_written(evo_vault, evolve):
    seed_tags(evo_vault)
    put(evo_vault, N10, f"## Summary\n\n{START}\n")
    code, out, _ = evolve(D)
    assert code == 1 and out["errors"][0]["code"] == "INVALID_EVOLVE_BLOCK" and note(evo_vault) == f"## Summary\n\n{START}\n"


def test_malformed_markers_in_older_note_skipped(evo_vault, evolve):
    put(evo_vault, note_rel(9), f"{START}\n{START}\n{END}\n")
    code, _, err = evolve(D)
    assert code == 0 and "INVALID_EVOLVE_BLOCK" in err


def test_write_failure_rolls_back(evo_vault, evolve, monkeypatch):
    seed_tags(evo_vault)
    before = note(evo_vault)
    import _lib.atomic_write as aw

    def boom(path, data):
        raise OSError("disk full")

    monkeypatch.setattr(aw, "atomic_write", boom)
    import importlib

    code, out, _ = evolve(D)
    assert code == 1 and out["errors"][0]["code"] == "WRITE_FAILED" and note(evo_vault) == before


def test_subprocess_smoke(evo_vault):
    seed_tags(evo_vault)
    r = subprocess.run([sys.executable, str(SCRIPT), D], capture_output=True, text=True, env={**os.environ, "GILBERTO_ROOT": str(evo_vault)})
    out = json.loads(r.stdout)
    assert r.returncode == 0 and out["status"] == "ok" and out["proposals"][0]["key"] == "ai"
