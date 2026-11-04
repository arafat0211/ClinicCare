from datetime import date, datetime, time

import pytest

from clinic.models import ValidationError
from clinic.parsing import parse_date, parse_datetime, parse_time


def test_parse_date_accepts_date_datetime_and_iso():
    assert parse_date(date(2030, 1, 7)) == date(2030, 1, 7)
    assert parse_date(datetime(2030, 1, 7, 9, 30)) == date(2030, 1, 7)
    assert parse_date(" 2030-01-07 ") == date(2030, 1, 7)


def test_parse_datetime_drops_seconds():
    assert parse_datetime("2030-01-07T09:30:45") == datetime(2030, 1, 7, 9, 30)
    assert parse_datetime(datetime(2030, 1, 7, 9, 30, 5)) == datetime(2030, 1, 7, 9, 30)


def test_parse_time():
    assert parse_time("09:15") == time(9, 15)
    assert parse_time(time(8)) == time(8)


@pytest.mark.parametrize("fn,value", [
    (parse_date, "07/01/2030"), (parse_datetime, "tomorrow"), (parse_time, "9am"),
])
def test_invalid_input_raises_validation_error(fn, value):
    with pytest.raises(ValidationError):
        fn(value)
