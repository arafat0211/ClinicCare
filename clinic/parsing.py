"""Small input converters shared by services and the web layer."""
from __future__ import annotations

from datetime import date, datetime, time
from typing import Union

from .models import ValidationError

DateLike = Union[date, str]
DateTimeLike = Union[datetime, str]
TimeLike = Union[time, str]


def parse_date(value: DateLike, field: str = "date") -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError:
        raise ValidationError(f"Invalid {field}: {value!r} (expected YYYY-MM-DD)") from None


def parse_datetime(value: DateTimeLike, field: str = "date/time") -> datetime:
    if isinstance(value, datetime):
        return value.replace(second=0, microsecond=0)
    try:
        return datetime.fromisoformat(str(value).strip()).replace(second=0, microsecond=0)
    except ValueError:
        raise ValidationError(f"Invalid {field}: {value!r} (expected YYYY-MM-DDTHH:MM)") from None


def parse_time(value: TimeLike, field: str = "time") -> time:
    if isinstance(value, time):
        return value
    try:
        return time.fromisoformat(str(value).strip())
    except ValueError:
        raise ValidationError(f"Invalid {field}: {value!r} (expected HH:MM)") from None
