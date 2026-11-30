import os
import time

from st_helpers import HERE, load

ingest = load(HERE.parent / "gilberto-process-ingest" / "script.py", "ingest_script")

KINDS = (("md", b"# note\n"), ("txt", b"plain\n"), ("pdf", b"%PDF-1.4\n\x00\xff"), ("html", b"<html></html>\n"))


def test_ac10_fifty_drops_scripted(root, env, run, capsys):
    names = {}
    for i in range(50):
        ext, data = KINDS[i % 4]
        n = f"drop-{i:02d}.{ext}"
        names[n] = data
        p = root / "_ingest" / n
        p.write_bytes(data)
        os.utime(p, (time.time() - 60,) * 2)
    for n in names:
        capsys.readouterr()
        assert ingest.main(["apply", f"--file={n}", "--pillar=intelligence", "--confidence=0.9"], env) == 0
    assert [p.name for p in (root / "_ingest").iterdir() if not p.name.startswith(".")] == []

    code, scan = run("scan")
    assert len(scan["items"]) == 50
    for it in scan["items"]:
        stem = it["file"].split("/")[1].rsplit(".", 1)[0]
        topic = "health" if int(stem[-2:]) % 2 else "unregistered"
        code, out = run("apply", f"--file={it['file']}", f"--topic={topic}", f"--entity={stem}")
        assert (code, out["status"]) == (0, "ok"), out
    assert run("finish")[1]["status"] == "ok"

    originals = list(root.glob("intelligence/*/ingest/_sources/*"))
    assert len(originals) == 50
    for n, data in names.items():
        stem, ext = n.rsplit(".", 1)
        (o,) = [p for p in originals if p.name == f"{stem}.{ext}"]
        assert o.read_bytes() == data
    entities = [p for p in root.glob("intelligence/*/ingest/*.md")]
    assert len(entities) == 50
    listed = "".join(p.read_text() for p in root.glob("intelligence/**/*.md") if p.name in ("intelligence.md", "health.md", "_uncategorized.md"))
    for e in entities:
        assert f"|{e.stem}]]" in listed, e
    assert sorted(p.name for p in (root / "intelligence").iterdir() if p.is_file()) == ["intelligence.md"]
    assert [p.name for p in (root / "_ingest").iterdir() if not p.name.startswith(".")] == []
