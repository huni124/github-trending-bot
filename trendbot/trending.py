"""GitHub Trending(일간) 페이지 읽기.

공식 API가 없어 페이지 HTML을 읽는다. 저장소가 하나도 안 읽히면 페이지 모양이 바뀐 것으로 보고
`TrendingError`를 올린다 — 엉터리 글을 올리지 않고 그날은 실패로 끝내 알림이 가게 한다.
"""

from __future__ import annotations

import html
import re

import requests

TRENDING_URL = "https://github.com/trending?since=daily"
TIMEOUT = (10, 30)
USER_AGENT = "github-trending-bot (+https://github.com/huni124/github-trending-bot)"

NAME_RE = re.compile(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}")
_ARTICLE = re.compile(r'<article class="Box-row">(.*?)</article>', re.S)
_HEADING = re.compile(r"<h2[^>]*>.*?href=\"/([^\"?#]+)\"", re.S)
_DESC = re.compile(r'<p class="col-9[^"]*">(.*?)</p>', re.S)
_LANG = re.compile(r'itemprop="programmingLanguage">([^<]+)<')
_TODAY = re.compile(r"([\d,]+)\s+stars?\s+today")
_TAG = re.compile(r"<[^>]+>")


class TrendingError(Exception):
    """페이지를 받지 못했거나 저장소를 하나도 읽지 못함."""


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAG.sub("", fragment))).strip()


def _number(s: str) -> int:
    return int(s.replace(",", ""))


def parse(page: str) -> list[dict]:
    """Trending 페이지 → 저장소 목록(페이지 차례). 이름 꼴이 틀린 줄은 버린다."""
    repos: list[dict] = []
    for article in _ARTICLE.findall(page):
        heading = _HEADING.search(article)
        if not heading:
            continue
        name = heading.group(1).strip("/")
        if not NAME_RE.fullmatch(name):
            continue
        total = re.search(rf'href="/{re.escape(name)}/stargazers"[^>]*>(.*?)</a>', article, re.S)
        today = _TODAY.search(article)
        desc = _DESC.search(article)
        lang = _LANG.search(article)
        repos.append(
            {
                "name": name,
                "url": f"https://github.com/{name}",
                "description": _text(desc.group(1)) if desc else "",
                "language": lang.group(1).strip() if lang else "",
                "stars_today": _number(today.group(1)) if today else 0,
                "stars_total": _number(_text(total.group(1))) if total and _text(total.group(1)) else None,
            }
        )
    return repos


def fetch(session=requests) -> list[dict]:
    try:
        resp = session.get(TRENDING_URL, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT)
    except requests.RequestException as e:
        raise TrendingError(f"Trending 페이지를 받지 못함: {type(e).__name__}") from None
    if resp.status_code != 200:
        raise TrendingError(f"Trending 페이지를 받지 못함: HTTP {resp.status_code}")
    repos = parse(resp.text)
    if not repos:
        raise TrendingError("Trending 페이지에서 저장소를 하나도 읽지 못함 — 페이지 모양이 바뀌었을 수 있다")
    return repos
