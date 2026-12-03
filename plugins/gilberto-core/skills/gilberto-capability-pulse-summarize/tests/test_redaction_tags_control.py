import json

import pytest
from sm_helpers import put

W = ("--since=2026-03-11", "--until=2026-03-11")

NOT_REDACTED = {
    "block-vet": "tags:\n  - vet\n",
    "scalar-insensitive": "tags: insensitive\n",
    "block-insensitive": "tags:\n  - insensitive\n",
    "flow-insensitive": "tags: [insensitive]\n",
    "scalar-sensitive-suffix": "tags: sensitive-data\n",
    "flow-multiline-benign": "tags: [vet,\n  walk]\n",
    "block-item-comment-benign": "tags:\n  - walk # note\n",
    "tags-and-tag-key-benign": "tags: [vet]\ntag: walk\n",
    "flow-trailing-comment-benign": "tags: [vet] # sensitive\n",
    "tags-absent": "",
    "tags-empty-flow": "tags: []\n",
    "tags-empty-scalar": "tags:\n",
    "non-tags-block-list": "aliases:\n  - sensitive\n",
}


@pytest.mark.parametrize("name", sorted(NOT_REDACTED))
def test_benign_tags_not_redacted_control(summarize, pvault, name):
    fm = f'---\ntype: note\ncreated: "2026-03-11"\nupdated: "2026-03-11"\n{NOT_REDACTED[name]}---\n\n# Heading\n'
    put(pvault, "pulse/ratko/v.md", fm)
    _, out = summarize(*W, root=pvault)
    v = {e["entity"]: e for s in out["subs"] for e in s["entities"]}["v"]
    assert v["redacted"] is False
    assert v["title"] == "Heading"


def test_tag_key_then_sensitive_tags_redacted_control(summarize, pvault):
    fm = '---\ntype: note\ncreated: "2026-03-11"\nupdated: "2026-03-11"\ntag: vet\ntags: [sensitive]\n---\n\n# SECRET-HEADING\n'
    put(pvault, "pulse/ratko/v.md", fm)
    _, out = summarize(*W, root=pvault)
    v = {e["entity"]: e for s in out["subs"] for e in s["entities"]}["v"]
    assert v["redacted"] is True
    assert v["title"] == "v"
    assert "SECRET" not in json.dumps(out)
