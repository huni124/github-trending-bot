"""슬랙 메시지 — 글(알림 · 미리 보기용)과 블록(채널에 보이는 것).

이름 · 링크는 Trending에서 읽은 저장소 이름으로 코드가 만든다. 요약(Claude 글)은 슬랙 특수 문자를 이스케이프한다.
"""

from __future__ import annotations

import datetime as dt

WEEKDAYS = "월화수목금토일"
HEADER = "🔥 오늘 뜨는 GitHub 저장소"
FOOTER = "설치하기 전에 코드와 스크립트를 꼭 확인하세요."


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def title(today: str) -> str:
    d = dt.date.fromisoformat(today)
    return f"{HEADER} · {d.month}월 {d.day}일({WEEKDAYS[d.weekday()]})"


def item_text(n: int, pick: dict) -> str:
    if pick.get("source") == "new":
        stars = f"⭐ {pick['stars_total']:,} · 생긴 지 {pick['age_days']}일"
    else:
        stars = f"⭐ 오늘 +{pick['stars_today']:,}"
    head = f"{n}. *<{pick['url']}|{pick['name']}>* {stars}"
    if pick.get("language"):
        head += f" · {esc(pick['language'])}"
    return f"{head}\n{esc(pick['summary'])}"


def render(digest: dict) -> str:
    items = [item_text(n, p) for n, p in enumerate(digest["picks"], 1)]
    return "\n\n".join([f"*{title(digest['today'])}*", *items, f"_{FOOTER}_"])


def to_blocks(digest: dict) -> list[dict]:
    """제목 · 항목(사이마다 구분선) · 끝 안내. 10개면 21칸(슬랙 상한 50)."""
    blocks: list[dict] = [{"type": "section", "text": {"type": "mrkdwn", "text": f"*{title(digest['today'])}*"}}]
    for n, p in enumerate(digest["picks"], 1):
        if n > 1:
            blocks.append({"type": "divider"})
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": item_text(n, p)}})
    blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": FOOTER}]})
    return blocks
