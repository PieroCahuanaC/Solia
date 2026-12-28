"""Unit tests for Peru (UTC-5 / America/Lima) clock helpers."""

from datetime import UTC, date, datetime, time, timedelta

from solia.domain import PERU_TIMEZONE, peru_current_time, peru_now, peru_today


def test_peru_timezone_is_fixed_utc_minus_5() -> None:
    assert PERU_TIMEZONE.utcoffset(None) == timedelta(hours=-5)


def test_utc_early_morning_maps_to_previous_peru_calendar_day() -> None:
    # 03:00:45 UTC on Dec 28 is 22:00:45 on Dec 27 in Lima (UTC-5).
    ref_utc = datetime(2026, 12, 28, 3, 0, 45, 123456, tzinfo=UTC)

    local_dt = peru_now(ref_utc)

    assert local_dt.tzinfo == PERU_TIMEZONE
    assert local_dt.year == 2026
    assert local_dt.month == 12
    assert local_dt.day == 27
    assert local_dt.hour == 22
    assert local_dt.minute == 0
    assert local_dt.second == 45
    assert peru_today(ref_utc) == date(2026, 12, 27)
    assert peru_current_time(ref_utc) == time(22, 0, 45)


def test_naive_reference_datetime_is_interpreted_as_utc() -> None:
    naive_utc = datetime(2026, 5, 1, 2, 15, 0)

    assert peru_today(naive_utc) == date(2026, 4, 30)
    assert peru_current_time(naive_utc) == time(21, 15, 0)


def test_default_live_clock_helpers_use_peru_timezone() -> None:
    now_pe = peru_now()
    today_pe = peru_today()
    time_pe = peru_current_time()

    assert now_pe.tzinfo == PERU_TIMEZONE
    assert isinstance(today_pe, date)
    assert time_pe.microsecond == 0
