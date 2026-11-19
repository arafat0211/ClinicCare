"""M3 Appointments - repositories AND observers are mocks (no database)."""
from datetime import datetime, timedelta
from unittest.mock import MagicMock, create_autospec

import pytest

from clinic.models import (
    Appointment,
    AppointmentStatus,
    InvalidTransitionError,
    NotFoundError,
    SlotUnavailableError,
)
from clinic.observers import AppointmentEventType, AppointmentObserver
from clinic.repositories import AppointmentRepository, DoctorRepository, PatientRepository
from clinic.services.appointments import AppointmentService, upcoming_days
from tests.conftest import MONDAY, NOW, SUNDAY


@pytest.fixture
def repos(patient, doctor):
    appts = create_autospec(AppointmentRepository, instance=True)
    appts.list_for_doctor_on.return_value = []
    appts.add.side_effect = lambda a: (setattr(a, "id", 99), a)[1]
    doctors = create_autospec(DoctorRepository, instance=True)
    doctors.get.side_effect = lambda i: doctor if i == doctor.id else None
    patients = create_autospec(PatientRepository, instance=True)
    patients.get.side_effect = lambda i: patient if i == patient.id else None
    return appts, doctors, patients


@pytest.fixture
def observer():
    return MagicMock(spec=AppointmentObserver)


@pytest.fixture
def service(repos, clock, observer):
    s = AppointmentService(*repos, slot_minutes=30, clock=clock)
    s.attach(observer)
    return s


def scheduled(start=datetime(2030, 1, 7, 9, 0)):
    return Appointment(id=99, patient_id=1, doctor_id=10, start=start,
                       end=start + timedelta(minutes=30))


# ---------------------------------------------------------------- free slots (US2)
def test_free_slots_cover_working_hours(service):
    slots = service.free_slots(10, MONDAY)
    assert slots[0] == datetime(2030, 1, 7, 9, 0)
    assert slots[-1] == datetime(2030, 1, 7, 11, 30)
    assert len(slots) == 6


def test_free_slots_hide_booked_but_not_cancelled(service, repos):
    booked = scheduled(datetime(2030, 1, 7, 9, 30))
    cancelled = scheduled(datetime(2030, 1, 7, 10, 0))
    cancelled.cancel()
    repos[0].list_for_doctor_on.return_value = [booked, cancelled]
    slots = service.free_slots(10, "2030-01-07")
    assert datetime(2030, 1, 7, 9, 30) not in slots
    assert datetime(2030, 1, 7, 10, 0) in slots


def test_free_slots_hide_past_times(repos, observer):
    s = AppointmentService(*repos, clock=lambda: datetime(2030, 1, 7, 10, 15))
    assert s.free_slots(10, MONDAY)[0] == datetime(2030, 1, 7, 10, 30)


def test_no_slots_on_leave_or_day_off(service, doctor):
    assert service.free_slots(10, SUNDAY) == []
    doctor.leave_days.add(MONDAY)
    assert service.free_slots(10, MONDAY) == []


def test_unknown_doctor(service):
    with pytest.raises(NotFoundError):
        service.free_slots(404, MONDAY)


# ---------------------------------------------------------------- booking (FR3, US5)
def test_book_saves_and_notifies_observers(service, repos, observer):
    appt = service.book(1, 10, "2030-01-07T09:30")
    assert appt.id == 99 and appt.end == datetime(2030, 1, 7, 10, 0)
    repos[0].add.assert_called_once_with(appt)
    observer.on_event.assert_called_once()
    event = observer.on_event.call_args.args[0]
    assert event.type is AppointmentEventType.BOOKED and event.appointment is appt
    assert event.patient.id == 1 and event.doctor.id == 10


@pytest.mark.parametrize("start,reason", [
    (datetime(2030, 1, 7, 7, 30), "past"),
    (datetime(2030, 1, 7, 13, 0), "not working"),
    (datetime(2030, 1, 13, 9, 0), "not working"),
    (datetime(2030, 1, 7, 9, 10), "grid"),
])
def test_book_rejects_bad_slot(service, repos, observer, start, reason):
    with pytest.raises(SlotUnavailableError, match=reason):
        service.book(1, 10, start)
    repos[0].add.assert_not_called()
    observer.on_event.assert_not_called()


def test_book_rejects_leave_day(service, doctor, observer):
    doctor.leave_days.add(MONDAY)
    with pytest.raises(SlotUnavailableError, match="leave"):
        service.book(1, 10, datetime(2030, 1, 7, 9))


def test_double_booking_from_repository_is_reported(service, repos, observer):
    repos[0].add.side_effect = SlotUnavailableError("already has an appointment")
    with pytest.raises(SlotUnavailableError):
        service.book(1, 10, datetime(2030, 1, 7, 9))
    observer.on_event.assert_not_called()


def test_unknown_patient(service):
    with pytest.raises(NotFoundError):
        service.book(404, 10, datetime(2030, 1, 7, 9))


def test_failing_observer_does_not_undo_booking(service, repos, observer):
    broken = MagicMock(spec=AppointmentObserver)
    broken.on_event.side_effect = RuntimeError("SMS gateway down")
    service.detach(observer)
    service.attach(broken)
    service.attach(observer)
    service.attach(observer)  # attaching twice has no effect
    appt = service.book(1, 10, datetime(2030, 1, 7, 9))
    assert appt.id == 99
    observer.on_event.assert_called_once()


def test_detached_observer_is_not_called(service, observer):
    service.detach(observer)
    service.detach(observer)
    service.book(1, 10, datetime(2030, 1, 7, 9))
    observer.on_event.assert_not_called()


# ---------------------------------------------------------------- reschedule / cancel / complete
def test_reschedule(service, repos, observer):
    repos[0].get.return_value = scheduled()
    appt = service.reschedule(99, datetime(2030, 1, 8, 10, 0))
    assert appt.start == datetime(2030, 1, 8, 10, 0)
    repos[0].update.assert_called_once_with(appt)
    event = observer.on_event.call_args.args[0]
    assert event.type is AppointmentEventType.RESCHEDULED
    assert event.previous_start == datetime(2030, 1, 7, 9, 0)


def test_reschedule_cancelled_is_refused(service, repos):
    a = scheduled()
    a.cancel()
    repos[0].get.return_value = a
    with pytest.raises(InvalidTransitionError):
        service.reschedule(99, datetime(2030, 1, 8, 10, 0))
    repos[0].update.assert_not_called()


@pytest.mark.parametrize("action,status,event_type", [
    ("cancel", AppointmentStatus.CANCELLED, AppointmentEventType.CANCELLED),
    ("complete", AppointmentStatus.COMPLETED, AppointmentEventType.COMPLETED),
])
def test_status_changes_notify(service, repos, observer, action, status, event_type):
    repos[0].get.return_value = scheduled()
    appt = getattr(service, action)(99)
    assert appt.status is status
    repos[0].update.assert_called_once_with(appt)
    assert observer.on_event.call_args.args[0].type is event_type


def test_get_missing_appointment(service, repos):
    repos[0].get.return_value = None
    with pytest.raises(NotFoundError):
        service.cancel(1)


def test_list_on_and_helpers(service, repos):
    service.list_on("2030-01-07")
    repos[0].list_on.assert_called_once_with(MONDAY)
    assert upcoming_days(MONDAY, 3)[-1].day == 9
    assert NOW.hour == 8


def test_slot_length_must_be_positive(repos):
    with pytest.raises(ValueError):
        AppointmentService(*repos, slot_minutes=0)
