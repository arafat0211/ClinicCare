"""Shared fixtures. All dates are in 2030 so tests never depend on today's date."""
from datetime import date, datetime, time

import pytest

from clinic.models import Doctor, Patient

# Monday 7 January 2030, 08:00 - "now" for every test that needs a clock.
NOW = datetime(2030, 1, 7, 8, 0)
MONDAY = date(2030, 1, 7)
TUESDAY = date(2030, 1, 8)
SUNDAY = date(2030, 1, 13)


@pytest.fixture
def clock():
    return lambda: NOW


@pytest.fixture
def patient():
    return Patient(id=1, name="Karim Uddin", dob=date(1990, 5, 1), phone="01711000001",
                   email="karim@example.com", preferred_channel="sms")


@pytest.fixture
def senior_patient():
    return Patient(id=2, name="Rahima Begum", dob=date(1950, 1, 1), phone="01711000002")


@pytest.fixture
def doctor():
    hours = {wd: (time(9, 0), time(12, 0)) for wd in range(5)}  # Mon-Fri 09:00-12:00
    return Doctor(id=10, name="Ayesha Rahman", specialisation="GP", base_fee=500.0,
                  working_hours=hours)


@pytest.fixture
def container(clock):
    """Fully wired application on an in-memory SQLite database."""
    from clinic.container import build_container  # imported lazily: exists from Sprint 3

    c = build_container(":memory:", clock=clock)
    yield c
    c.db.close()
