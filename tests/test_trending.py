from pathlib import Path

import pytest
import requests

from trendbot import trending

PAGE = (Path(__file__).parent / "fixtures" / "trending_daily.html").read_text(encoding="utf-8")


class Resp:
    def __init__(self, status=200, text=""):
        self.status_code, self.text = status, text


class Session:
    def __init__(self, result):
        self.result, self.calls = result, []

    def get(self, url, headers=None, timeout=None):
        self.calls.append((url, headers, timeout))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def test_parse_real_page():
    repos = trending.parse(PAGE)
    assert [r["name"] for r in repos] == ["Niko1221/Strata", "andrewyng/openworker", "RinDig/icm-architect"]
    strata, openworker, icm = repos
    assert strata["url"] == "https://github.com/Niko1221/Strata"
    assert (strata["stars_today"], strata["stars_total"], strata["language"]) == (1170, 54646, "C++")
    assert strata["description"]
    assert (openworker["stars_today"], openworker["stars_total"], openworker["language"]) == (427, 21563, "Python")
    assert openworker["description"] == ""
    assert (icm["stars_today"], icm["stars_total"]) == (2723, 7596)


def test_parse_drops_odd_names():
    page = '<article class="Box-row"><h2><a href="/a/b/c">x</a></h2></article>'
    page += '<article class="Box-row"><h2><a href="/ok-owner/ok.repo">x</a></h2> 12 stars today</article>'
    repos = trending.parse(page)
    assert [r["name"] for r in repos] == ["ok-owner/ok.repo"]
    assert repos[0]["stars_today"] == 12 and repos[0]["stars_total"] is None and repos[0]["language"] == ""


def test_parse_unescapes_description():
    page = (
        '<article class="Box-row"><h2><a href="/o/r">x</a></h2>'
        '<p class="col-9 color-fg-muted my-1 pr-4">\n  A &amp; B <g-emoji>🚀</g-emoji> tool\n</p></article>'
    )
    assert trending.parse(page)[0]["description"] == "A & B 🚀 tool"


def test_fetch_ok():
    s = Session(Resp(200, PAGE))
    assert len(trending.fetch(s)) == 3
    url, headers, _ = s.calls[0]
    assert url == trending.TRENDING_URL and "github-trending-bot" in headers["User-Agent"]


@pytest.mark.parametrize(
    "result,word",
    [(requests.ConnectionError("x"), "ConnectionError"), (Resp(503), "HTTP 503"), (Resp(200, "<html></html>"), "모양")],
)
def test_fetch_failures(result, word):
    with pytest.raises(trending.TrendingError) as e:
        trending.fetch(Session(result))
    assert word in str(e.value)
