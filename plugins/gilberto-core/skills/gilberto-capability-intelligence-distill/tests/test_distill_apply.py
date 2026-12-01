import json

from distill_helpers import DAY, result

L1, L2 = "intelligence/health/acme/e1", "intelligence/health/acme/e2"


def todo(text="call doctor", link=L1):
    return {"todo": text, "link": link}


def apply(run, data, **kw):
    return run("apply", f"--date={DAY}", stdin=data if isinstance(data, str) else json.dumps(data), **kw)


def tasks_file(vault):
    return (vault / "journey" / "tasks.md").read_text()


def test_apply_appends_todo_with_link(run, vault):
    code, _, out = apply(run, result(claims=[{"claim": "c", "links": [L1]}], contradictions=[{"a": "x", "b": "y", "links": [L1, L2]}], todos=[todo()]))
    line = "- [ ] call doctor — [[intelligence/health/acme/e1|e1]]"
    assert code == 0 and out["status"] == "ok" and out["written"] == [line] and out["skipped"] == []
    assert list(out) == ["status", "date", "claims", "contradictions", "todos", "written", "skipped", "errors"]
    assert line in tasks_file(vault).splitlines()


def test_tasks_created_with_frontmatter(run, vault):
    apply(run, result(todos=[todo()]))
    assert tasks_file(vault).startswith("---\ntype: tasks\n")


def test_existing_tasks_kept(run, vault):
    (vault / "journey" / "tasks.md").write_text("---\ntype: tasks\n---\n\n- [ ] old\n")
    apply(run, result(todos=[todo()]))
    assert "- [ ] old\n" in tasks_file(vault)


def test_apply_twice_is_idempotent(run, vault):
    data = result(todos=[todo()])
    apply(run, data)
    before = tasks_file(vault)
    code, _, out = apply(run, data)
    assert code == 0 and out["written"] == [] and out["skipped"][0]["reason"] == "skipped (idempotent)"
    assert tasks_file(vault) == before


def test_empty_day_no_write(run, vault):
    code, _, out = apply(run, result(), FAKE_TOPICS="[]")
    assert code == 0 and out["written"] == [] and not (vault / "journey" / "tasks.md").exists()


def test_invalid_link_writes_nothing(run, vault):
    code, _, out = apply(run, result(todos=[todo(), todo("x", "intelligence/health/acme/ghost")]))
    assert code == 1 and out["errors"][0]["code"] == "INVALID_LINK"
    assert not (vault / "journey" / "tasks.md").exists()


def test_invalid_link_in_claims(run):
    code, _, out = apply(run, result(claims=[{"claim": "c", "links": ["nope"]}]))
    assert code == 1 and out["errors"][0]["code"] == "INVALID_LINK"


def test_invalid_result_cases(run, vault):
    bad = [
        "not json",
        "[]",
        {"date": DAY},
        result(todos=[{"todo": "a\nb", "link": L1}]),
        result(todos=[todo("x" * 201)]),
        result(todos=[{"todo": "a"}]),
        result(claims=[{"claim": "c", "links": []}]),
        result(contradictions=[{"a": "x", "links": [L1]}]),
        {**result(), "date": "2026-01-01"},
        {**result(), "extra": 1},
        result(todos="x"),
    ]
    for b in bad:
        code, _, out = apply(run, b)
        assert code == 1 and out["errors"][0]["code"] == "INVALID_RESULT", b
    assert not (vault / "journey" / "tasks.md").exists()


def test_todo_200_chars_ok(run):
    code, _, _ = apply(run, result(todos=[todo("x" * 200)]))
    assert code == 0


def test_bad_args(run):
    code, _, out = run("apply", "--date=bad", stdin="{}")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"


def test_scan_failure_propagates(run, vault):
    code, _, out = apply(run, result(todos=[todo()]), FAKE_EXIT="1")
    assert code == 1 and out["errors"][0]["code"] == "SCAN_FAILED"
    assert not (vault / "journey" / "tasks.md").exists()
