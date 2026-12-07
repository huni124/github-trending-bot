"""쉬는 날 판정.

주말 + `holidays`의 한국 공휴일 + `config/days_off.txt` − `config/workdays.txt`.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import holidays

WEEKEND_LABEL = "주말 소식 포함"
HOLIDAY_LABEL = "휴일 소식 포함"


@dataclass(frozen=True)
class Overrides:
    days_off: frozenset[dt.date] = field(default_factory=frozenset)
    workdays: frozenset[dt.date] = field(default_factory=frozenset)


def _read_dates(path: Path) -> frozenset[dt.date]:
    if not path.exists():
        return frozenset()
    out = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            out.add(dt.date.fromisoformat(line))
    return frozenset(out)


def load_overrides(config_dir: Path) -> Overrides:
    return Overrides(_read_dates(config_dir / "days_off.txt"), _read_dates(config_dir / "workdays.txt"))


NO_OVERRIDES = Overrides()


@lru_cache(maxsize=8)
def _kr_holidays(year: int):
    return holidays.country_holidays("KR", years=[year])


def is_workday(day: dt.date, ov: Overrides = NO_OVERRIDES) -> bool:
    if day in ov.workdays:
        return True
    if day in ov.days_off:
        return False
    if day.weekday() >= 5:
        return False
    return day not in _kr_holidays(day.year)


def previous_workday(day: dt.date, ov: Overrides = NO_OVERRIDES) -> dt.date:
    d = day - dt.timedelta(days=1)
    while not is_workday(d, ov):
        d -= dt.timedelta(days=1)
    return d


def workdays_between(first: dt.date, today: dt.date, ov: Overrides = NO_OVERRIDES) -> int:
    """`first` 다음 날부터 `today`까지(오늘 포함, first 날은 빼고)의 출근일 수."""
    count = 0
    d = first + dt.timedelta(days=1)
    while d <= today:
        if is_workday(d, ov):
            count += 1
        d += dt.timedelta(days=1)
    return count


def label(today: dt.date, ov: Overrides = NO_OVERRIDES) -> str:
    """지난 출근일과 오늘 사이에 쉬는 평일이 있으면 «휴일 소식 포함», 주말만 있으면 «주말 소식 포함»."""
    prev = previous_workday(today, ov)
    between = [prev + dt.timedelta(days=i) for i in range(1, (today - prev).days)]
    if any(d.weekday() < 5 for d in between):
        return HOLIDAY_LABEL
    if between:
        return WEEKEND_LABEL
    return ""
