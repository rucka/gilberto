import os

import pytest

from _lib import plugins
from _lib.result import MechanicError

HEAD5 = "| Plugin | Version | Installed | Enabled | Routes |\n| ------ | ------- | --------- | ------- | ------ |\n"
HEAD3 = "| Plugin | Version | Installed |\n| ------ | ------- | --------- |\n"
HEAD4 = "| Plugin | Version | Installed | Enabled |\n| ------ | ------- | --------- | ------- |\n"


@pytest.fixture
def root(tmp_path):
    return os.path.realpath(tmp_path)


def put(root, body, head=HEAD5):
    os.makedirs(os.path.join(root, "anatomy"), exist_ok=True)
    with open(os.path.join(root, "anatomy/plugins.md"), "w") as f:
        f.write(f"---\ntype: anatomy-plugins\n---\n\n# Plugins\n\n{head}{body}")


def code(fn, *a):
    with pytest.raises(MechanicError) as e:
        fn(*a)
    return e.value


def test_ac4_enabled_sorted_by_name_bytes(root):
    put(root, "| zed | 1.0.0 | d | yes | next=z, surface=zs |\n| Alpha | 1 | d | yes | next=ua |\n| beta | 1 | d | yes | next=b |\n| gamma | 1 | d | yes | surface=g |\n")
    assert plugins.routes(root, "next") == [
        {"plugin": "Alpha", "skill": "ua"},
        {"plugin": "beta", "skill": "b"},
        {"plugin": "zed", "skill": "z"},
    ]
    assert plugins.routes(root, "surface") == [{"plugin": "gamma", "skill": "g"}, {"plugin": "zed", "skill": "zs"}]


def test_ac4_none_is_empty(root):
    put(root, "| a | 1 | d | yes |  |\n")
    assert plugins.routes(root, "reflect") == []


def test_ac5_disabled_omitted_row_kept(root):
    put(root, "| a | 1 | d | no | next=x |\n")
    assert plugins.routes(root, "next") == []
    put(root, "| a | 1 | d | yes | next=x |\n")
    assert plugins.routes(root, "next") == [{"plugin": "a", "skill": "x"}]


@pytest.mark.parametrize("head,row", [(HEAD3, "| a | 1 | d |\n"), (HEAD4, "| a | 1 | d | yes |\n")])
def test_ac6_legacy_registry_no_routes(root, head, row):
    put(root, row, head)
    assert plugins.routes(root, "next") == []
    assert plugins.rows(root) == [{"plugin": "a", "enabled": True, "routes": {}}]


def test_ac6_legacy_disabled(root):
    put(root, "| a | 1 | d | no |\n", HEAD4)
    assert plugins.rows(root)[0]["enabled"] is False


@pytest.mark.parametrize("cell", ["next", "next=", "next=Bad", "next=a/b", "next=..", "foo=x", "next=a, next=b", "next=a,, surface", "next=a;surface=b"])
def test_ac7_malformed_cell_fails_closed(root, cell):
    put(root, f"| good | 1 | d | yes | surface=ok |\n| bad | 1 | d | yes | {cell} |\n")
    e = code(plugins.routes, root, "surface")
    assert e.code == "INVALID_REGISTRY" and e.extra["plugin"] == "bad" and e.extra["detail"]


def test_ac7_disabled_row_still_validated(root):
    put(root, "| bad | 1 | d | no | foo=x |\n")
    assert code(plugins.routes, root, "next").code == "INVALID_REGISTRY"


@pytest.mark.parametrize("p", ["status", "", "Next", None])
def test_ac8_invalid_process(root, p):
    assert code(plugins.routes, root, p).code == "INVALID_PROCESS"


def test_ac8_missing_file_is_empty(root):
    assert plugins.routes(root, "next") == []


def test_cli_golden_row_integration(root):
    # row format written by apps/cli/src/commands/plugin/registry.ts (cross-ref)
    put(root, "| pulse | 1.2.3 | 2026-01-01 | yes | next=pulse-next, surface=pulse-brief |\n")
    assert plugins.routes(root, "next") == [{"plugin": "pulse", "skill": "pulse-next"}]
    assert plugins.routes(root, "surface") == [{"plugin": "pulse", "skill": "pulse-brief"}]
