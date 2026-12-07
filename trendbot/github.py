"""GitHub API — 새로 생긴 에이전트 도구 검색, 저장소 주인 계정이 만들어진 때, README 앞부분.

Actions에서는 `GITHUB_TOKEN`(실행마다 주어지는 읽기 토큰)을 붙여 한도를 넓힌다. 실패는 «모름»으로 돌려준다:
계정 나이를 모르면 거르지 않고, README를 못 받으면 빈 글로 Claude에 넘긴다(설명만으로 판단).
"""

from __future__ import annotations

import datetime as dt
import math
import os

import requests

from . import timeutil
from .trending import NAME_RE

API = "https://api.github.com"
TIMEOUT = (10, 30)
README_LIMIT = 12_000  # 글자. README 앞부분만 — 무엇을 하는 저장소인지는 앞에서 드러난다

# 새로 생긴 에이전트 도구 — 전체 Trending엔 하루 1~3개뿐이라 후보를 넓힌다(사용자 결정 2026-12-07:
# rea처럼 «코딩 에이전트에 붙여 쓰는 CLI · MCP · 스킬 · 플러그인»이 뜨길). 잡음은 Claude가 거른다.
SEARCH_QUERIES = (
    "topic:mcp-server",
    "topic:mcp",
    "topic:claude-code",
    "topic:claude-skills",
    "topic:agent-skills",
    "mcp in:name,description",
    "claude in:name,description",
    "skill in:name,description",
    "agent in:name,description",
)
NEW_DAYS = 7  # 이 날수 안에 생긴 저장소
NEW_MIN_STARS = 100  # 이만큼 넘게 받은 것만
SEARCH_PER_PAGE = 30
DESCRIPTION_LIMIT = 300


def _headers(accept: str) -> dict:
    h = {"Accept": accept, "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "github-trending-bot"}
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def _new_repo(it: dict, now: dt.datetime) -> dict | None:
    name = it.get("full_name")
    if not isinstance(name, str) or not NAME_RE.fullmatch(name) or it.get("fork"):
        return None
    created = timeutil.parse_iso(it["created_at"])
    age_days = max(1, math.ceil((now - created).total_seconds() / 86400))
    stars = int(it["stargazers_count"])
    return {
        "name": name,
        "url": f"https://github.com/{name}",
        "description": (it.get("description") or "").strip()[:DESCRIPTION_LIMIT],
        "language": it.get("language") or "",
        "stars_today": None,
        "stars_total": stars,
        "age_days": age_days,
        "source": "new",
        "heat": stars // age_days,  # 하루 평균 별 — Trending의 오늘 별과 견줘 차례를 정한다
    }


def search_new(now: dt.datetime, session=requests) -> tuple[list[dict], int]:
    """최근 `NEW_DAYS`일 안에 생긴 에이전트 도구 주제 · 낱말 저장소 중 별 `NEW_MIN_STARS` 넘은 것.

    돌려주는 값: (목록, 실패한 검색 수).

    검색 하나가 실패해도 나머지는 쓴다(Trending만으로도 게시는 된다).
    """
    since = (now - dt.timedelta(days=NEW_DAYS)).date().isoformat()
    found: dict[str, dict] = {}
    failed = 0
    for query in SEARCH_QUERIES:
        params = {
            "q": f"{query} created:>={since} stars:>={NEW_MIN_STARS}",
            "sort": "stars",
            "order": "desc",
            "per_page": SEARCH_PER_PAGE,
        }
        try:
            resp = session.get(
                f"{API}/search/repositories",
                params=params,
                headers=_headers("application/vnd.github+json"),
                timeout=TIMEOUT,
            )
            if resp.status_code != 200:
                failed += 1
                continue
            items = resp.json()["items"]
        except (requests.RequestException, ValueError, KeyError, TypeError):
            failed += 1
            continue
        for it in items:
            try:
                repo = _new_repo(it, now)
            except (KeyError, ValueError, TypeError):
                continue
            if repo and repo["name"] not in found:
                found[repo["name"]] = repo
    return list(found.values()), failed


def owner_created(owner: str, session=requests) -> dt.datetime | None:
    try:
        resp = session.get(f"{API}/users/{owner}", headers=_headers("application/vnd.github+json"), timeout=TIMEOUT)
        if resp.status_code != 200:
            return None
        return timeutil.parse_iso(resp.json()["created_at"])
    except (requests.RequestException, ValueError, KeyError, TypeError):
        return None


def readme(name: str, session=requests) -> str:
    try:
        headers = _headers("application/vnd.github.raw")
        resp = session.get(f"{API}/repos/{name}/readme", headers=headers, timeout=TIMEOUT)
    except requests.RequestException:
        return ""
    if resp.status_code != 200:
        return ""
    return (resp.text or "")[:README_LIMIT]
