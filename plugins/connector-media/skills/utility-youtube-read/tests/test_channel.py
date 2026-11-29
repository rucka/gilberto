import json

import pytest

from yt_helpers import Ytdlp, fixture, info

CH = "https://www.youtube.com/@some.handle"
IDS = ["vid00000001", "vid00000002", "vid00000003", "vid00000004", "vid00000005"]


class ChannelYtdlp(Ytdlp):
    """`--flat-playlist` call -> newest-first `entries`; per-video calls answer for the id in the source URL."""

    def __init__(self, ids=IDS, bad=(), listing=None, **kw):
        super().__init__(**kw)
        self.ids, self.bad, self.listing = ids, set(bad), listing

    def __call__(self, argv, cwd, timeout):
        if "--flat-playlist" in argv:
            self.calls.append(argv)
            if self.fail:
                f = self.fail.pop(0)
                if f:
                    return f[0], "", f[1]
            return 0, json.dumps(self.listing if self.listing is not None else {"entries": [{"id": i} for i in self.ids]}), ""
        vid = argv[-1].rsplit("=", 1)[-1]
        if vid in self.bad:
            self.calls.append(argv)
            return 1, "", "ERROR: Private video"
        self.meta = info(id=vid, title=f"Title {vid}")
        return super().__call__(argv, cwd, timeout)


@pytest.fixture
def chan(mod):
    def set_(**kw):
        mod._runner = ChannelYtdlp(**kw)
        return mod._runner

    return set_


def listing_calls(y):
    return [c for c in y.calls if "--flat-playlist" in c]


@pytest.mark.parametrize(
    "path,canon",
    [
        ("/@some.handle", "/@some.handle"),
        ("/@some.handle/videos", "/@some.handle"),
        ("/channel/UC123_abc-DEF", "/channel/UC123_abc-DEF"),
        ("/c/SomeName/videos", "/c/SomeName"),
        ("/user/legacyname", "/user/legacyname"),
    ],
)
def test_channel_forms_list_videos_tab(mod, chan, run, path, canon):
    y = chan(ids=[])
    code, out, _ = run("--url=https://www.youtube.com" + path)
    assert (code, out) == (0, {"items": []})
    argv = listing_calls(y)[0]
    assert argv[-1] == "https://www.youtube.com" + canon + "/videos"


def test_newest_unseen_capped_by_max_default_3(chan, run, root):
    chan()
    code, out, _ = run(f"--url={CH}")
    assert code == 0 and [i["id"] for i in out["items"]] == IDS[:3]
    assert all((root / i["path"]).is_file() for i in out["items"])


def test_max_flag(chan, run):
    chan()
    assert [i["id"] for i in run(f"--url={CH}", "--max=1")[1]["items"]] == IDS[:1]


@pytest.mark.parametrize("bad", ["0", "-1", "x"])
def test_max_invalid(chan, run, bad):
    chan()
    code, out, _ = run(f"--url={CH}", f"--max={bad}")
    assert code == 1 and out["errors"][0]["code"] in ("provider", "INVALID_ARGS")


def test_rerun_only_new_videos(chan, run, root):
    chan()
    run(f"--url={CH}")
    state = json.loads((root / "_ingest/.youtube-read/_state.json").read_text())
    assert sorted(v["fetched"][0] for v in state.values()) == sorted(IDS[:3])
    chan(ids=IDS)
    assert [i["id"] for i in run(f"--url={CH}")[1]["items"]] == IDS[3:]
    assert run(f"--url={CH}")[1] == {"items": []}
    assert len(list((root / "_ingest").glob("*.md"))) == 5


def test_seen_do_not_consume_max(chan, run):
    chan()
    run(f"--url={CH}")
    assert [i["id"] for i in run(f"--url={CH}", "--max=1")[1]["items"]] == IDS[3:4]


def test_one_failing_video_skipped_others_continue(chan, run, capsys):
    chan(bad=[IDS[0]])
    code, out, err = run(f"--url={CH}")
    assert code == 0 and [i["id"] for i in out["items"]] == IDS[1:3]
    assert IDS[0] in err and "not-found" in err


def test_all_failing_exit_1_first_error(chan, run, root):
    chan(bad=IDS)
    code, out, _ = run(f"--url={CH}", "--max=2")
    assert code == 1 and out["errors"][0]["code"] == "not-found"
    assert not list((root / "_ingest").glob("*.md"))


def test_budget_stops_starting_videos(mod, chan, run):
    chan()
    t = iter([0, 0, 100, 100, 100])
    mod._clock = lambda: next(t)
    assert [i["id"] for i in run(f"--url={CH}")[1]["items"]] == IDS[:1]
    assert mod.BUDGET == 90


def test_unknown_channel_not_found(chan, run):
    chan(fail=[(1, "ERROR: HTTP Error 404: Not Found")])
    code, out, _ = run(f"--url={CH}")
    assert code == 1 and out["errors"][0]["code"] == "not-found"


def test_empty_channel(chan, run):
    chan(listing={"entries": []})
    assert run(f"--url={CH}") == (0, {"items": []}, "")


@pytest.mark.parametrize("listing", [{"entries": [{"id": "bad id!"}, {}, "x", {"id": IDS[0]}]}, {"id": "x"}, []])
def test_listing_garbage_tolerated(chan, run, listing):
    chan(listing=listing)
    code, out, _ = run(f"--url={CH}")
    assert code == 0 and [i["id"] for i in out["items"]] == ([IDS[0]] if isinstance(listing, dict) and "entries" in listing else [])


def test_unreadable_listing(mod, run):
    mod._runner = lambda argv, cwd, timeout: (0, "not json", "")
    assert run(f"--url={CH}")[1]["errors"][0]["code"] == "provider"


@pytest.mark.parametrize("url", ["https://www.youtube.com/playlist?list=PL123456", "https://www.youtube.com/@a/shorts", "https://www.youtube.com/channel/", "https://www.youtube.com/@a/b/videos", "https://evil.com/@some.handle", "https://youtu.be/@x"])
def test_non_channel_paths_unchanged(chan, run, url):
    y = chan()
    code, out, _ = run(f"--url={url}")
    assert code == 1 and out["errors"][0]["code"] == "provider" and not listing_calls(y)


def test_single_video_unaffected(chan, run):
    y = chan()
    code, out, _ = run("--url=https://www.youtube.com/watch?v=abc123XYZ_-")
    assert code == 0 and not listing_calls(y)
