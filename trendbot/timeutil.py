"""시각 · 날짜 다루기. 시각 기록은 UTC ISO8601, 날짜 기록 · 표시는 KST."""

from __future__ import annotations

import datetime as dt

UTC = dt.UTC
KST = dt.timezone(dt.timedelta(hours=9), "KST")


def now_utc() -> dt.datetime:
    return dt.datetime.now(UTC).replace(microsecond=0)


def to_iso(t: dt.datetime) -> str:
    """UTC 시각을 `2026-12-02T01:17:00Z` 꼴로."""
    return t.astimezone(UTC).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s: str) -> dt.datetime:
    t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    if t.tzinfo is None:
        t = t.replace(tzinfo=UTC)
    return t.astimezone(UTC)


def kst_date(t: dt.datetime) -> dt.date:
    return t.astimezone(KST).date()


def kst_date_str(t: dt.datetime) -> str:
    return kst_date(t).isoformat()
