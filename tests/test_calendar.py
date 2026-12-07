import datetime as dt

from trendbot.calendar_kr import (
    HOLIDAY_LABEL,
    WEEKEND_LABEL,
    Overrides,
    is_workday,
    label,
    load_overrides,
    previous_workday,
    workdays_between,
)

D = dt.date


def test_weekday_weekend_and_public_holiday():
    assert is_workday(D(2026, 12, 7)) is True  # 월
    assert is_workday(D(2026, 12, 5)) is False  # 토
    assert is_workday(D(2026, 12, 25)) is False  # 금, 기독탄신일
    assert is_workday(D(2027, 2, 9)) is False  # 화, 설날 대체 휴일


def test_overrides_add_day_off_and_workday():
    ov = Overrides(days_off=frozenset({D(2026, 12, 24)}), workdays=frozenset({D(2026, 12, 25)}))
    assert is_workday(D(2026, 12, 24), ov) is False
    assert is_workday(D(2026, 12, 25), ov) is True


def test_load_overrides_skips_comments_and_blanks(tmp_path):
    (tmp_path / "days_off.txt").write_text("# 설명\n\n2026-12-24  # 창립기념일\n", encoding="utf-8")
    ov = load_overrides(tmp_path)  # workdays.txt 없음
    assert ov.days_off == frozenset({D(2026, 12, 24)})
    assert ov.workdays == frozenset()


def test_previous_workday_skips_holiday_and_weekend():
    assert previous_workday(D(2026, 12, 28)) == D(2026, 12, 24)  # 25 금 공휴일, 26 · 27 주말
    assert previous_workday(D(2026, 12, 8)) == D(2026, 12, 7)


def test_workdays_between_boundaries():
    mon, tue, wed = D(2026, 12, 7), D(2026, 12, 8), D(2026, 12, 9)
    assert workdays_between(mon, mon) == 0
    assert workdays_between(mon, tue) == 1
    assert workdays_between(mon, wed) == 2
    assert workdays_between(D(2026, 12, 4), mon) == 1  # 금 → 월
    assert workdays_between(D(2026, 12, 24), D(2026, 12, 28)) == 1  # 목 → (금 공휴일) → 월


def test_label():
    assert label(D(2026, 12, 8)) == ""  # 화: 월과 사이에 날이 없음
    assert label(D(2026, 12, 7)) == WEEKEND_LABEL  # 월: 토 · 일
    assert label(D(2026, 12, 28)) == HOLIDAY_LABEL  # 월: 금 공휴일 + 주말
    assert label(D(2027, 2, 10)) == HOLIDAY_LABEL  # 수: 설 연휴


def test_label_counts_manual_day_off_as_holiday():
    ov = Overrides(days_off=frozenset({D(2026, 12, 7)}))
    assert label(D(2026, 12, 8), ov) == HOLIDAY_LABEL
