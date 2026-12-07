"""GitHub API — 저장소 주인 계정이 만들어진 때, README 앞부분.

Actions에서는 `GITHUB_TOKEN`(실행마다 주어지는 읽기 토큰)을 붙여 한도를 넓힌다. 실패는 «모름»으로 돌려준다:
계정 나이를 모르면 거르지 않고, README를 못 받으면 빈 글로 Claude에 넘긴다(설명만으로 판단).
"""

from __future__ import annotations

import datetime as dt
import os

import requests

from . import timeutil

API = "https://api.github.com"
TIMEOUT = (10, 30)
README_LIMIT = 12_000  # 글자. README 앞부분만 — 무엇을 하는 저장소인지는 앞에서 드러난다


def _headers(accept: str) -> dict:
    h = {"Accept": accept, "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "github-trending-bot"}
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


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
