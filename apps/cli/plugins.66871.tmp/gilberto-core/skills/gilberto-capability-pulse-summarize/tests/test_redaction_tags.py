import json

import pytest
from sm_helpers import put

W = ("--since=2026-03-11", "--until=2026-03-11")


def _doc(tags_block):
    return f'---\ntype: note\ncreated: "2026-03-11"\nupdated: "2026-03-11"\n{tags_block}---\n\n# SECRET-HEADING\n\nSECRET-BODY\n'


SENSITIVE_VARIANTS = {
    "block": "tags:\n  - sensitive\n",
    "block-mixed": "tags:\n  - vet\n  - sensitive\n",
    "block-unindented": "tags:\n- sensitive\n",
    "block-quoted": 'tags:\n  - "sensitive"\n',
    "block-hash-quoted": 'tags:\n  - "#sensitive"\n',
    "scalar": "tags: sensitive\n",
    "scalar-comma": "tags: vet, sensitive\n",
    "scalar-space": "tags: vet sensitive\n",
    "flow-upper": "tags: [Sensitive]\n",
    "scalar-upper": "tags: SENSITIVE\n",
    "hash-prefix": 'tags: ["#sensitive"]\n',
    "tag-key": "tag: sensitive\n",
    "flow-multiline": "tags: [vet,\n  sensitive]\n",
    "block-scalar-literal": "tags: |\n  sensitive\n",
    "scalar-continuation": "tags: vet\n  sensitive\n",
    "block-item-comment": "tags:\n  - sensitive # note\n",
    "tags-flow-then-tag-key": "tags: [vet]\ntag: sensitive\n",
    "quoted-scalar-double": 'tags: "sensitive"\n',
    "quoted-scalar-single": "tags: 'sensitive'\n",
    "quoted-scalar-multi": 'tags: "vet, sensitive"\n',
    "block-single-quoted": "tags:\n  - 'sensitive'\n",
    "block-single-hash-quoted": "tags:\n  - '#sensitive'\n",
    "block-indent-4": "tags:\n    - sensitive\n",
    "block-indent-tab": "tags:\n\t- sensitive\n",
    "block-blank-line": "tags:\n\n  - sensitive\n",
    "block-trailing-space": "tags:\n  - sensitive   \n",
    "flow-trailing-comment": "tags: [sensitive] # note\n",
    "scalar-trailing-comment": "tags: sensitive # note\n",
    "uninterpretable-nested-flow": "tags: [[sensitive]]\n",
    "uninterpretable-block-flow-item": "tags:\n  - [sensitive]\n",
    "key-case-block": "Tags:\n  - sensitive\n",
    "key-case-upper-flow": "TAGS: [sensitive]\n",
    "uninterpretable-mapping": "tags: {a: b}\n",
    "uninterpretable-nonstring-list": "tags: [1, 2]\n",
}


def _entity(summarize, pvault, block):
    put(pvault, "pulse/ratko/v.md", _doc(block))
    _, out = summarize(*W, root=pvault)
    return {e["entity"]: e for s in out["subs"] for e in s["entities"]}["v"], out


@pytest.mark.parametrize("name", sorted(SENSITIVE_VARIANTS))
def test_sensitive_tag_variants_redacted_ac4(summarize, pvault, name):
    v, out = _entity(summarize, pvault, SENSITIVE_VARIANTS[name])
    assert v["redacted"] is True
    assert v["title"] == "v"
    assert v["tags"] == []
    assert "SECRET" not in json.dumps(out)
