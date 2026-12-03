import ast
import json

from li_helpers import OUT, SCRIPT

FIELDS = ["post_id", "date", "impressions", "reactions", "comments", "shares", "clicks", "source"]


def test_ac1_export_to_structured_rows(run, drop, rows, root):
    code, out, _ = run(f"--export={drop('export.csv')}")
    assert code == 0 and out["status"] == "ok" and out["written"] == [OUT]
    assert out["path"] == "export" and out["rows"] == 2
    r = rows()
    assert [list(x) for x in r] == [FIELDS, FIELDS]
    assert r[0] == {"post_id": "urn:li:share:1001", "date": "2026-01-05", "impressions": 1200, "reactions": 30,
                    "comments": 4, "shares": 2, "clicks": 55, "source": "export"}
    assert r[1]["date"] == "2026-01-12" and r[1]["post_id"] == "urn:li:share:1002"


def test_ac2_api_absent_falls_back_to_export(run, drop, rows):
    code, out, _ = run("--api=_ingest/nope.json", f"--export={drop('export.csv')}")
    assert code == 0 and out["path"] == "export" and out["apiUnavailable"] is True
    assert {x["source"] for x in rows()} == {"export"}


def test_ac2_export_same_schema_as_api(run, drop, rows):
    run(f"--export={drop('export.csv')}")
    export_keys = list(rows()[0])
    run(f"--api={drop('api.json')}")
    assert list(rows()[-1]) == export_keys


def test_ac3_api_normalised(run, drop, rows):
    code, out, _ = run(f"--api={drop('api.json')}")
    assert code == 0 and out["path"] == "api" and out["rows"] == 2
    r = rows()
    assert r[0]["source"] == "api" and r[0]["impressions"] == 500
    assert r[1]["reactions"] is None and r[1]["clicks"] is None


def test_api_malformed_json_is_error_not_fallback(run, root, drop, tmp_path):
    (root / "_ingest" / "bad.json").write_text("{nope")
    code, out, _ = run("--api=_ingest/bad.json", f"--export={drop('export.csv')}")
    assert code == 1 and out["errors"][0]["code"] == "MALFORMED_API"
    assert not (root / OUT).exists()


def test_ac4_no_scraping_or_network():
    tree = ast.parse(SCRIPT.read_text())
    mods = {n.names[0].name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import)}
    mods |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert not mods & {"urllib", "requests", "http", "socket", "httpx", "bs4", "selenium", "playwright", "subprocess"}


def test_idempotent_reingest(run, drop, rows, root):
    p = drop("export.csv")
    run(f"--export={p}")
    first = (root / OUT).read_bytes()
    code, out, _ = run(f"--export={p}")
    assert code == 0 and len(rows()) == 2 and (root / OUT).read_bytes() == first


def test_upsert_replaces_same_key(run, drop, rows, root):
    run(f"--export={drop('export.csv')}")
    (root / "_ingest" / "export.csv").write_text(
        "Post ID,Post publish date,Impressions\nurn:li:share:1001,2026-01-05,9999\n"
    )
    run("--export=_ingest/export.csv")
    r = rows()
    assert len(r) == 2
    assert [x for x in r if x["post_id"].endswith("1001")][0]["impressions"] == 9999


def test_missing_metric_columns_null_not_zero(run, drop, rows):
    run(f"--export={drop('export_missing_metrics.csv')}")
    r = rows()[0]
    assert r["impressions"] == 1200 and r["reactions"] is None
    assert r["comments"] is None and r["shares"] is None and r["clicks"] is None


def test_extra_columns_ignored_and_reported(run, drop, rows):
    code, out, _ = run(f"--export={drop('export_extra_cols.csv')}")
    assert code == 0 and out["unknownColumns"] == ["Audience Mood", "Campaign"]
    assert list(rows()[0]) == FIELDS


def test_malformed_export_errors_nothing_written(run, drop, root):
    for name in ("export_malformed.csv", "export_bad_metric.csv"):
        code, out, _ = run(f"--export={drop(name)}")
        assert code == 1 and out["errors"][0]["code"] == "MALFORMED_EXPORT"
        assert not (root / "projects").exists()


def test_malformed_leaves_existing_output_untouched(run, drop, root):
    run(f"--export={drop('export.csv')}")
    before = (root / OUT).read_bytes()
    code, _, _ = run(f"--export={drop('export_bad_metric.csv')}")
    assert code == 1 and (root / OUT).read_bytes() == before


def test_empty_export_zero_rows_notice(run, drop, root):
    code, out, _ = run(f"--export={drop('export_empty.csv')}")
    assert code == 0 and out["rows"] == 0 and "empty" in out["notice"]
    assert json.loads((root / OUT).read_text())["rows"] == []


def test_zero_byte_export_is_empty(run, root):
    (root / "_ingest" / "z.csv").write_text("")
    code, out, _ = run("--export=_ingest/z.csv")
    assert code == 0 and out["rows"] == 0


def test_path_outside_ingest_rejected(run, root, tmp_path):
    (root / "secret.csv").write_text("x")
    code, out, _ = run("--export=secret.csv")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_PATH"
    code, out, _ = run("--export=_ingest/../secret.csv")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_PATH"


def test_missing_export_and_no_args(run, root):
    code, out, _ = run("--export=_ingest/missing.csv")
    assert code == 1 and out["errors"][0]["code"] == "INVALID_PATH"
    code, out, _ = run()
    assert code == 1 and out["errors"][0]["code"] == "INVALID_ARGS"


def test_no_root(mod, capsys):
    code = mod.main(["--export=_ingest/x.csv"], {})
    assert code == 1 and json.loads(capsys.readouterr().out)["errors"][0]["code"] == "INVALID_PATH"


def test_corrupt_existing_output_errors(run, drop, root):
    (root / "projects" / "editorial").mkdir(parents=True)
    (root / OUT).write_text("{nope")
    code, out, _ = run(f"--export={drop('export.csv')}")
    assert code == 1 and out["errors"][0]["code"] == "CORRUPT_OUTPUT"
    assert (root / OUT).read_text() == "{nope"


def test_write_failure_leaves_nothing(mod, run, drop, root, monkeypatch):
    def boom(*a, **k):
        raise OSError("disk")

    monkeypatch.setattr(mod, "atomic_write", boom)
    try:
        run(f"--export={drop('export.csv')}")
    except OSError:
        pass
    assert not (root / "projects").exists()
