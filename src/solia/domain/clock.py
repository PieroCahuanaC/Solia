"""Pure-Python Peru (UTC-5 / America/Lima) clock helpers with zero third-party dependencies."""

from datetime import UTC, date, datetime, time, timedelta, timezone

PERU_TIMEZONE = timezone(timedelta(hours=-5))


def peru_now(reference_utc: datetime | None = None) -> datetime:
    """Return the current Peru local datetime (fixed UTC-5, no DST).

    Args:
        reference_utc: Optional UTC datetime for deterministic testing. If naive, treated as UTC.
    """
    if reference_utc is None:
        return datetime.now(PERU_TIMEZONE)
    aware = reference_utc if reference_utc.tzinfo is not None else reference_utc.replace(tzinfo=UTC)
    return aware.astimezone(PERU_TIMEZONE)


def peru_today(reference_utc: datetime | None = None) -> date:
    """Return the current legal emission date in Peru (UTC-5)."""
    return peru_now(reference_utc).date()


def peru_current_time(reference_utc: datetime | None = None) -> time:
    """Return the current legal emission time in Peru (UTC-5, whole seconds)."""
    return peru_now(reference_utc).time().replace(microsecond=0)
