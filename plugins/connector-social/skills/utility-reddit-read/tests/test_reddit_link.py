import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "gilberto-core/skills"))
from _lib.connector import ConnectorError
from reddit_link import parse


@pytest.mark.parametrize("host", ["reddit.com", "www.reddit.com", "old.reddit.com", "new.reddit.com", "WWW.Reddit.com"])
def test_accepts_reddit_hosts(host):
    assert parse(f"https://{host}/r/Python/comments/1abc2d/a_title/") == ("python", "1abc2d")


@pytest.mark.parametrize("url", [
    "https://www.reddit.com/r/python/comments/1abc2d",
    "https://www.reddit.com/r/python/comments/1abc2d/",
    "https://www.reddit.com/r/python/comments/1abc2d/slug?utm_source=share&x=1",
])
def test_accepts_thread_path_shapes(url):
    assert parse(url) == ("python", "1abc2d")


def test_redd_it_has_no_community():
    assert parse("https://redd.it/1abc2d") == (None, "1abc2d")


@pytest.mark.parametrize("url", [
    "http://www.reddit.com/r/python/comments/1abc2d/",
    "https://www.reddit.com/r/python/s/AbCdEf",
    "https://www.reddit.com/s/AbCdEf",
    "https://user@www.reddit.com/r/python/comments/1abc2d/",
    "https://user:pw@redd.it/1abc2d",
    "https://www.reddit.com.evil.test/r/python/comments/1abc2d/",
    "https://evilreddit.com/r/python/comments/1abc2d/",
    "https://example.com/r/python/comments/1abc2d/",
    "https://www.reddit.com:8443/r/python/comments/1abc2d/",
    "https://www.reddit.com/r/python/comments/",
    "https://www.reddit.com/r/python/comments/!bad/",
    "https://www.reddit.com/r/python/comments/1ABC2D/",
    "https://www.reddit.com/r/python/comments/12345678901/",
    "https://www.reddit.com/r/p/comments/1abc2d/",
    "https://www.reddit.com/r/py thon/comments/1abc2d/",
    "https://www.reddit.com/user/x/comments/1abc2d/",
    "https://redd.it/1abc2d/extra",
    "https://redd.it/",
    "https://www.reddit.com/r/python/comments/1abc2d/\n",
    "https://www.reddit.com/r/python/comments/1abc2d/ ",
    "",
    None,
])
def test_rejects_unsupported_links(url):
    with pytest.raises(ConnectorError) as err:
        parse(url)
    assert err.value.code == "provider"
