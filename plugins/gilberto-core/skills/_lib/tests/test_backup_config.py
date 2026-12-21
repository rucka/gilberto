import os

import pytest

from _lib import backup_config as bc
from _lib import integrations
from _lib.result import MechanicError


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "vault"
    (r / "anatomy" / "integrations").mkdir(parents=True)
    return str(r)


def code(fn):
    with pytest.raises(MechanicError) as e:
        fn()
    return e.value


def test_add_creates_file_vault_id_and_validates(root, tmp_path):
    cfg = bc.add(root, {"name": "sync", "kind": "local", "target": str(tmp_path / "Dropbox")})
    assert len(cfg["vault_id"]) == 32
    integrations.validate_integration(bc.path(root))
    again = bc.load(root)
    assert again["vault_id"] == cfg["vault_id"]
    assert again["destinations"] == [{"name": "sync", "kind": "local", "target": str(tmp_path / "Dropbox"), "auto_write": False}]


def test_add_keeps_vault_id_and_replaces_same_name(root, tmp_path):
    a = bc.add(root, {"name": "d", "kind": "dropbox", "target": "work"})
    b = bc.add(root, {"name": "d", "kind": "dropbox", "target": "home", "auto_write": True})
    bc.add(root, {"name": "x", "kind": "internxt", "target": "default"})
    cfg = bc.load(root)
    assert cfg["vault_id"] == a["vault_id"] == b["vault_id"]
    assert {d["name"]: d for d in cfg["destinations"]}["d"] == {"name": "d", "kind": "dropbox", "target": "home", "auto_write": True}
    assert len(cfg["destinations"]) == 2


@pytest.mark.parametrize("dest", [
    {"name": "a", "kind": "ftp", "target": "x"},
    {"name": "Bad Name", "kind": "dropbox", "target": "w"},
    {"name": "a", "kind": "local", "target": "relative/path"},
    {"name": "a", "kind": "local", "target": "/a|b"},
    {"name": "a", "kind": "dropbox", "target": "has space"},
    {"name": "a", "kind": "dropbox", "target": ""},
])
def test_invalid_destinations_refused(root, dest):
    assert code(lambda: bc.add(root, dest)).code == "INVALID_DESTINATION"
    assert not os.path.exists(bc.path(root))


def test_secret_looking_value_rejected_and_never_written(root):
    token = "sk-" + "a" * 40
    assert code(lambda: bc.add(root, {"name": "a", "kind": "dropbox", "target": token})).code in ("SECRET_IN_CONFIG", "INVALID_DESTINATION")
    assert not os.path.exists(bc.path(root))
    assert code(lambda: bc.add(root, {"name": "sk-" + "c" * 40, "kind": "dropbox", "target": "w"})).code in ("SECRET_IN_CONFIG", "INVALID_DESTINATION")


def test_valid_profile_and_folder_slugs_are_not_a_secret_when_combined(root):
    target = "qa295-live/gilberto-qa-dropbox-295-live"
    assert len(target) >= 32
    bc.add(root, {"name": "qa295", "kind": "dropbox", "target": target})
    assert bc.load(root)["destinations"][0]["target"] == target
    assert code(lambda: bc.add(root, {"name": "b", "kind": "dropbox", "target": "w/" + "a" * 40})).code == "SECRET_IN_CONFIG"
    assert code(lambda: bc.add(root, {"name": "c", "kind": "dropbox", "target": "a" * 40 + "/f"})).code == "SECRET_IN_CONFIG"


def test_cadence_roundtrip_and_pick(root):
    bc.add(root, {"name": "a", "kind": "local", "target": "/x"})
    cfg = bc.load(root)
    cfg["cadence"] = "daily 02:30"
    bc.save(root, cfg)
    assert bc.load(root)["cadence"] == "daily 02:30"
    assert [d["name"] for d in bc.pick(bc.load(root))] == ["a"]
    assert code(lambda: bc.pick(bc.load(root), ["zz"])).code == "INVALID_DESTINATION"


def test_pick_without_destinations(root):
    assert code(lambda: bc.pick(bc.load(root))).code == "INVALID_DESTINATION"


def test_load_missing_is_empty(root):
    assert bc.load(root) == {"vault_id": None, "cadence": None, "destinations": []}


def test_provider_target_may_carry_a_backup_folder(root):
    bc.add(root, {"name": "d", "kind": "dropbox", "target": "work/team-a"})
    assert bc.load(root)["destinations"][0]["target"] == "work/team-a"


@pytest.mark.parametrize("target", ["work/../x", "work//x", "work/", "/work", "work/a/b", "work/UP", "work/.."])
def test_provider_target_folder_must_be_one_slug(root, target):
    assert code(lambda: bc.add(root, {"name": "d", "kind": "dropbox", "target": target})).code == "INVALID_DESTINATION"
