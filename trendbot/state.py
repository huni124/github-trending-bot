"""게시 기록 `data/state.json`.

- `seen`: 이미 본 저장소 → 처음 본 날. 소개한 것과 거른 것 둘 다 — 다음 날 다시 고르지도, 다시 Claude에 묻지도 않는다.
- `posted_dates`: 게시를 마친 날(올릴 것이 없어 건너뛴 날도).
- `pending`: 올리는 중 표시(자물쇠). 보내기 전에 푸시하고, 성공하면 `state_after`로 바꾼다.
"""

from __future__ import annotations

import copy
import datetime as dt
from pathlib import Path

from . import store

KEEP_SEEN_DAYS = 365
KEEP_POSTED_DATES = 30


def empty_state() -> dict:
    return {"seen": {}, "posted_dates": [], "pending": None}


def load_state(data_dir: Path) -> dict:
    state = empty_state()
    state.update(store.load_json(data_dir / store.STATE_FILE, {}))
    return state


def save_state(data_dir: Path, state: dict) -> None:
    store.save_json(data_dir / store.STATE_FILE, state)


def settle_pending(state: dict, today: dt.date) -> dict:
    """지난 날의 «올리는 중» 표시는 올라간 것으로 보고 `state_after`를 기록으로 옮긴다."""
    pending = state.get("pending")
    if pending and pending["date"] < today.isoformat():
        after = copy.deepcopy(pending["state_after"])
        after["pending"] = None
        return after
    return state


def posted_today(state: dict, today: dt.date) -> bool:
    day = today.isoformat()
    pending = state.get("pending")
    return day in state.get("posted_dates", []) or bool(pending and pending["date"] == day)


def seen_names(state: dict) -> set[str]:
    return set(state.get("seen", {}))


def state_after(before: dict, digest: dict) -> dict:
    """게시(또는 올릴 것 없음)를 마치면 쓸 기록 — 소개한 것 · 거른 것을 `seen`에, 오늘을 `posted_dates`에."""
    today = dt.date.fromisoformat(digest["today"])
    after = copy.deepcopy(before)
    seen = dict(after.get("seen", {}))
    for name in [*(p["name"] for p in digest["picks"]), *(r["name"] for r in digest["rejected"])]:
        seen.setdefault(name, digest["today"])
    since = (today - dt.timedelta(days=KEEP_SEEN_DAYS)).isoformat()
    after["seen"] = {k: v for k, v in sorted(seen.items()) if v >= since}
    after["posted_dates"] = sorted({*after.get("posted_dates", []), digest["today"]})[-KEEP_POSTED_DATES:]
    after["pending"] = None
    return after
