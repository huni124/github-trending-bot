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


NOW = dt.datetime(2026, 12, 7, 9, 0, tzinfo=dt.UTC)


def hit(name, stars, created, **kw):
    return {
        "full_name": name,
        "description": "에이전트 도구",
        "language": "TypeScript",
        "stargazers_count": stars,
        "created_at": created,
        "fork": False,
        **kw,
    }


class SearchSession:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append((url, params))
        r = self.replies.pop(0) if self.replies else Resp(200, data={"items": []})
        if isinstance(r, Exception):
            raise r
        return r


def test_search_new_builds_repos_and_dedupes():
    first = Resp(
        200,
        data={
            "items": [
                hit("o/mcp", 2800, "2026-12-03T09:00:00Z"),
                hit("o/forked", 900, "2026-12-05T00:00:00Z", fork=True),
            ]
        },
    )
    second = Resp(
        200,
        data={"items": [hit("o/mcp", 2800, "2026-12-03T09:00:00Z"), hit("bad name/x", 500, "2026-12-05T00:00:00Z")]},
    )
    s = SearchSession([first, second])
    repos, failed = github.search_new(NOW, s)
    assert failed == 0 and len(s.calls) == len(github.SEARCH_QUERIES)
    assert repos == [
        {
            "name": "o/mcp",
            "url": "https://github.com/o/mcp",
            "description": "에이전트 도구",
            "language": "TypeScript",
            "stars_today": None,
            "stars_total": 2800,
            "age_days": 4,
            "source": "new",
            "heat": 700,
        }
    ]
    url, params = s.calls[0]
    assert url == "https://api.github.com/search/repositories"
    assert params["q"] == "topic:mcp-server created:>=2026-11-30 stars:>=100" and params["sort"] == "stars"


def test_search_new_survives_failures():
    s = SearchSession([requests.Timeout(), Resp(403), Resp(200, data={"oops": 1})])
    repos, failed = github.search_new(NOW, s)
    assert repos == [] and failed == 3


def test_search_new_age_is_at_least_one_day():
    s = SearchSession([Resp(200, data={"items": [hit("o/fresh", 300, "2026-12-07T08:00:00Z")]})])
    (repo,), _ = github.search_new(NOW, s)
    assert repo["age_days"] == 1 and repo["heat"] == 300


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
