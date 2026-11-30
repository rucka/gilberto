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


def test_c_r0_1_distinct_items_keep_order(root):
    put(root, "act/e/core.md", "e", ["b", "a"], [{"cron": "x"}, {"cron": "y"}])
    r = playbook.resolve(root, "act", "e")
    assert r["dispatch_to"] == ["b", "a"]
    assert r["triggers"] == [{"cron": "x"}, {"cron": "y"}]


def test_c_r0_1e_cross_file_dict_items_first_wins(root):
    put(root, "act/e/core.md", "e", [], [{"cron": "x"}, {"cron": "y"}])
    put(root, "act/e/p.md", "e", [], [{"cron": "y"}, {"cron": "z"}])
    r = playbook.resolve(root, "act", "e")
    assert r["triggers"] == [{"cron": "x"}, {"cron": "y"}, {"cron": "z"}]
