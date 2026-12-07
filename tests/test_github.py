import datetime as dt

import requests

from trendbot import github


class Resp:
    def __init__(self, status=200, text="", data=None):
        self.status_code, self.text, self._data = status, text, data

    def json(self):
        if self._data is None:
            raise ValueError("no json")
        return self._data


class Session:
    def __init__(self, result):
        self.result, self.calls = result, []

    def get(self, url, headers=None, timeout=None):
        self.calls.append((url, headers))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def test_owner_created(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "ghs_test")
    s = Session(Resp(200, data={"created_at": "2026-11-30T01:02:03Z"}))
    assert github.owner_created("someone", s) == dt.datetime(2026, 11, 30, 1, 2, 3, tzinfo=dt.UTC)
    url, headers = s.calls[0]
    assert url == "https://api.github.com/users/someone" and headers["Authorization"] == "Bearer ghs_test"


def test_owner_created_unknown_is_none(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    assert github.owner_created("x", Session(Resp(404))) is None
    assert github.owner_created("x", Session(Resp(200, data={}))) is None
    assert github.owner_created("x", Session(requests.Timeout())) is None
    s = Session(Resp(200, data={"created_at": "2020-01-01T00:00:00Z"}))
    github.owner_created("x", s)
    assert "Authorization" not in s.calls[0][1]


def test_readme_cut_and_failures():
    s = Session(Resp(200, text="가" * (github.README_LIMIT + 50)))
    assert len(github.readme("o/r", s)) == github.README_LIMIT
    assert s.calls[0][0] == "https://api.github.com/repos/o/r/readme"
    assert s.calls[0][1]["Accept"] == "application/vnd.github.raw"
    assert github.readme("o/r", Session(Resp(404, text="Not Found"))) == ""
    assert github.readme("o/r", Session(requests.ConnectionError())) == ""
