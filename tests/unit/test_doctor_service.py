"""M2 Doctors and schedules - repositories mocked."""
from datetime import date, datetime, time
from unittest.mock import create_autospec

import pytest

from clinic.models import Appointment, NotFoundError, ValidationError
from clinic.repositories import AppointmentRepository, DoctorRepository
from clinic.services.doctors import DoctorService, leave_days_sorted, uniform_hours


@pytest.fixture
def repo():
    r = create_autospec(DoctorRepository, instance=True)
    r.add.side_effect = lambda d: (setattr(d, "id", 7), d)[1]
    return r


@pytest.fixture
def appt_repo():
    r = create_autospec(AppointmentRepository, instance=True)
    r.list_for_doctor_on.return_value = []
    return r


@pytest.fixture
def service(repo, appt_repo):
    return DoctorService(repo, appt_repo)


def test_uniform_hours():
    assert uniform_hours([0, 2], "09:00", "13:30") == {
        0: (time(9), time(13, 30)), 2: (time(9), time(13, 30))}


def test_add_doctor(service, repo):
    d = service.add_doctor("Ayesha Rahman", "GP", "500", {0: ("09:00", "12:00")})
    assert d.id == 7 and d.base_fee == 500.0 and d.working_hours[0] == (time(9), time(12))
    repo.add.assert_called_once()


@pytest.mark.parametrize("kwargs,message", [
    ({"name": ""}, "Name"),
    ({"specialisation": " "}, "Specialisation"),
    ({"base_fee": -1}, "negative"),
    ({"base_fee": "abc"}, "number"),
    ({"working_hours": {0: ("12:00", "09:00")}}, "end after"),
    ({"working_hours": {9: ("09:00", "12:00")}}, "Weekday"),
    ({"working_hours": {0: ("9am", "12:00")}}, "start time"),
])
def test_add_doctor_validation(service, repo, kwargs, message):
    data = {"name": "Ayesha Rahman", "specialisation": "GP", "base_fee": 500}
    data.update(kwargs)
    with pytest.raises(ValidationError, match=message):
        service.add_doctor(**data)
    repo.add.assert_not_called()


def test_set_hours_and_fee(service, repo, doctor):
    repo.get.return_value = doctor
    service.set_working_hours(10, {5: ("10:00", "14:00")})
    assert doctor.working_hours == {5: (time(10), time(14))}
    service.set_fee(10, 650)
    assert doctor.base_fee == 650
    assert repo.update.call_count == 2


def test_record_leave(service, repo, appt_repo, doctor):
    repo.get.return_value = doctor
    service.record_leave(10, "2030-01-07")
    repo.add_leave.assert_called_once_with(10, date(2030, 1, 7))
    assert date(2030, 1, 7) in doctor.leave_days


def test_leave_refused_when_appointments_exist(service, repo, appt_repo, doctor):
    repo.get.return_value = doctor
    appt_repo.list_for_doctor_on.return_value = [
        Appointment(patient_id=1, doctor_id=10, start=datetime(2030, 1, 7, 9),
                    end=datetime(2030, 1, 7, 9, 30))]
    with pytest.raises(ValidationError, match="1 appointment"):
        service.record_leave(10, date(2030, 1, 7))
    repo.add_leave.assert_not_called()


def test_cancelled_appointments_do_not_block_leave(service, repo, appt_repo, doctor):
    repo.get.return_value = doctor
    a = Appointment(patient_id=1, doctor_id=10, start=datetime(2030, 1, 7, 9),
                    end=datetime(2030, 1, 7, 9, 30))
    a.cancel()
    appt_repo.list_for_doctor_on.return_value = [a]
    service.record_leave(10, "2030-01-07")
    repo.add_leave.assert_called_once()


def test_get_missing(service, repo):
    repo.get.return_value = None
    with pytest.raises(NotFoundError):
        service.get(1)
    repo.list_all.return_value = []
    assert service.list_all() == []


def test_leave_days_sorted(doctor):
    doctor.leave_days = {date(2030, 3, 1), date(2030, 1, 1), date(2029, 1, 1)}
    assert leave_days_sorted(doctor, date(2030, 1, 1)) == [date(2030, 1, 1), date(2030, 3, 1)]
