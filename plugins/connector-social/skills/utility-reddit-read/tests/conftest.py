import http.client
import json

import pytest


class FakeHTTPS:
    """Replays (status, body) replies; an Exception reply is raised. Records requests."""

    def __init__(self, replies):
        self.replies, self.requests, self.hosts = list(replies), [], []

    def __call__(self, host, timeout=None):
        self.hosts.append(host)
        self.timeout = timeout
        return self

    def request(self, method, path, body=None, headers=None):
        self.requests.append((method, path, body, dict(headers or {})))

    def getresponse(self):
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        self.status, self.body = reply
        self.headers = {}
        return self

    def getheader(self, name, default=None):
        return self.headers.get(name, default)

    def read(self, amt=None):
        data = self.body if isinstance(self.body, bytes) else json.dumps(self.body).encode()
        return data if amt is None else data[:amt]

    def close(self):
        pass


@pytest.fixture
def https(monkeypatch):
    def install(*replies):
        fake = FakeHTTPS(replies)
        monkeypatch.setattr(http.client, "HTTPSConnection", fake)
        return fake

    return install
