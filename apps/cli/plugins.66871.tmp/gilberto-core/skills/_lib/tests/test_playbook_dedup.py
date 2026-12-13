import json
import os

import pytest

from _lib import playbook

PB = "anatomy/playbooks"


@pytest.fixture
def root(tmp_path):
    return os.path.realpath(tmp_path)


def put(root, rel, event, dispatch, triggers, silence=()):
    p = os.path.join(root, PB, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    fm = {"event": event, "triggers": triggers, "dispatch_to": dispatch, "silence_learned": list(silence)}
    lines = "\n".join(f"{k}: {json.dumps(v)}" for k, v in fm.items())
    with open(p, "w") as f:
        f.write(f"---\n{lines}\n---\nbody\n")


def test_w_r0_1_dedup_within_one_file(root):
    put(root, "act/e/core.md", "e", ["a", "a"], [{"cron": "x"}, {"cron": "x"}])
    r = playbook.resolve(root, "act", "e")
    assert r["dispatch_to"] == ["a"]
    assert r["triggers"] == [{"cron": "x"}]


def test_w_r0_1b_dedup_within_file_and_across_files_first_wins(root):
    put(root, "act/e/core.md", "e", ["a", "b", "a"], [])
    put(root, "act/e/p.md", "e", ["c", "b", "c"], [])
    assert playbook.resolve(root, "act", "e")["dispatch_to"] == ["a", "b", "c"]


def test_w_r0_1c_silence_learned_dict_items_dedup(root):
    put(root, "act/e/core.md", "e", [], [], silence=[{"a": 1}, {"a": 1}])
    assert playbook.resolve(root, "act", "e")["silence_learned"] == [{"a": 1}]


def test_w_r0_1d_legacy_flat_with_dup_then_core_first_wins(root):
    put(root, "act/e.md", "e", ["a", "a"], [])
    put(root, "act/e/core.md", "e", ["a", "b"], [])
    assert playbook.resolve(root, "act", "e")["dispatch_to"] == ["a", "b"]
