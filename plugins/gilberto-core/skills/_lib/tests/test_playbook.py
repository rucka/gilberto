import json
import os

import pytest

from _lib import playbook
from _lib.result import MechanicError

PB = "anatomy/playbooks"


def put(root, rel, event, dispatch=(), triggers=None, silence=None, body="body\n", raw=None):
    p = os.path.join(root, PB, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    fm = {"event": event, "triggers": triggers or [], "dispatch_to": list(dispatch), "silence_learned": silence or []}
    lines = "\n".join(f"{k}: {json.dumps(v)}" for k, v in fm.items())
    with open(p, "w") as f:
        f.write(raw if raw is not None else f"---\n{lines}\n---\n{body}")
    return p


@pytest.fixture
def root(tmp_path):
    return os.path.realpath(tmp_path)


def test_ac1_order_dedup_parts(root):
    put(root, "surface/e/zeta.md", "e", ["c", "a"], [{"cron": "z"}], body="Z\n")
    put(root, "surface/e/core.md", "e", ["a", "b"], [{"cron": "c"}], [{"s": 1}], body="C\n")
    put(root, "surface/e/alpha.md", "e", ["d"], [{"cron": "c"}], [{"s": 1}, {"s": 2}], body="A\n")
    r = playbook.resolve(root, "surface", "e")
    assert r == {
        "event": "e",
        "triggers": [{"cron": "c"}, {"cron": "z"}],
        "dispatch_to": ["a", "b", "d", "c"],
        "silence_learned": [{"s": 1}, {"s": 2}],
        "parts": [
            {"contributor": "core", "file": f"{PB}/surface/e/core.md", "body": "C\n"},
            {"contributor": "alpha", "file": f"{PB}/surface/e/alpha.md", "body": "A\n"},
            {"contributor": "zeta", "file": f"{PB}/surface/e/zeta.md", "body": "Z\n"},
        ],
    }


def test_byte_order_filenames(root):
    put(root, "act/e/a.md", "e")
    put(root, "act/e/Z.md", "e")
    assert [p["contributor"] for p in playbook.resolve(root, "act", "e")["parts"]] == ["Z", "a"]


def test_ac2_legacy_flat_before_core(root):
    put(root, "act/e.md", "e", ["x"], body="L\n")
    put(root, "act/e/core.md", "e", ["y"], body="C\n")
    put(root, "act/e/p.md", "e", ["x", "z"])
    r = playbook.resolve(root, "act", "e")
    assert [(p["contributor"], p["file"]) for p in r["parts"]] == [
        ("core", f"{PB}/act/e.md"),
        ("core", f"{PB}/act/e/core.md"),
        ("p", f"{PB}/act/e/p.md"),
    ]
    assert r["dispatch_to"] == ["x", "y", "z"]


def test_ac2_legacy_alone(root):
    put(root, "act/e.md", "e", ["x"])
    assert playbook.resolve(root, "act", "e")["parts"][0]["contributor"] == "core"


def test_ac3_contributors_only(root):
    put(root, "next/e/b.md", "e", ["2"])
    put(root, "next/e/a.md", "e", ["1"])
    assert playbook.resolve(root, "next", "e")["dispatch_to"] == ["1", "2"]


def test_ac4_none(root):
    assert playbook.resolve(root, "next", "e") is None
    os.makedirs(os.path.join(root, PB, "next/e"))
    assert playbook.resolve(root, "next", "e") is None


def test_ignored_entries(root):
    put(root, "ingest/e/core.md", "e", ["a"])
    d = os.path.join(root, PB, "ingest/e")
    open(os.path.join(d, ".hidden.md"), "w").write("garbage")
    open(os.path.join(d, "notes.txt"), "w").write("garbage")
    os.makedirs(os.path.join(d, "sub.md"))
    os.makedirs(os.path.join(d, "sub2"))
    put(root, "ingest/e/sub2/x.md", "e")
    assert [p["contributor"] for p in playbook.resolve(root, "ingest", "e")["parts"]] == ["core"]


def test_missing_keys_are_empty(root):
    put(root, "reflect/e/p.md", "e", raw="---\nevent: e\n---\nb\n")
    r = playbook.resolve(root, "reflect", "e")
    assert (r["triggers"], r["dispatch_to"], r["silence_learned"]) == ([], [], [])


@pytest.mark.parametrize(
    "raw",
    [
        "no frontmatter\n",
        "---\nevent: other\ndispatch_to: []\n---\n",
        "---\nevent: e\ndispatch_to: \"str\"\n---\n",
        "---\nevent: e\ndispatch_to: [1]\n---\n",
        "---\nevent: e\ntriggers: {\"a\": 1}\n---\n",
        "---\nevent: e\nsilence_learned: [\"x\"]\n---\n",
        "---\ndispatch_to: []\n---\n",
    ],
)
def test_ac5_invalid_shape_returns_nothing(root, raw):
    put(root, "surface/e/core.md", "e", ["ok"])
    put(root, "surface/e/bad.md", "e", raw=raw)
    with pytest.raises(MechanicError) as e:
        playbook.resolve(root, "surface", "e")
    d = e.value.as_dict()
    assert d["code"] == "INVALID_PLAYBOOK" and d["file"] == f"{PB}/surface/e/bad.md" and d["detail"]


def test_ac5_unreadable(root):
    p = put(root, "surface/e/bad.md", "e")
    open(p, "wb").write(b"---\nevent: \xff\xfe\n---\n")
    with pytest.raises(MechanicError) as e:
        playbook.resolve(root, "surface", "e")
    assert e.value.code == "INVALID_PLAYBOOK" and e.value.as_dict()["file"] == f"{PB}/surface/e/bad.md"


def test_bad_domain_and_slug(root):
    with pytest.raises(MechanicError) as e:
        playbook.resolve(root, "pulse", "e")
    assert e.value.code == "INVALID_DOMAIN"
    for bad in ("../x", "A b", ""):
        with pytest.raises(MechanicError) as e:
            playbook.resolve(root, "act", bad)
        assert e.value.code == "INVALID_SLUG"


def test_domains_single_source():
    assert playbook.DOMAINS == ("ingest", "structure", "surface", "act", "reflect", "next")


def test_dedup_core_position(root):
    put(root, "act/e/core.md", "e", ["s", "t"])
    put(root, "act/e/a.md", "e", ["t", "s", "u"])
    assert playbook.resolve(root, "act", "e")["dispatch_to"] == ["s", "t", "u"]


def test_ac8_cli_dest_layout_merges_after_core(root):
    put(root, "structure/intelligence-ingested/core.md", "intelligence-ingested", ["core-step"])
    put(root, "structure/intelligence-ingested/my-plugin.md", "intelligence-ingested", ["plugin-step"])
    r = playbook.resolve(root, "structure", "intelligence-ingested")
    assert [p["contributor"] for p in r["parts"]] == ["core", "my-plugin"]
    assert r["dispatch_to"] == ["core-step", "plugin-step"]
