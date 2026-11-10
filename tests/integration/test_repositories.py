"""Integration tests: real SQLite (in memory), no mocks."""
from datetime import date, datetime, time

import pytest

from clinic.database import Database
from clinic.models import (
    Appointment,
    AppointmentStatus,
    Doctor,
    Invoice,
    Message,
    Patient,
    SlotUnavailableError,
    ValidationError,
)
from clinic.repositories import (
    SqliteAppointmentRepository,
    SqliteDoctorRepository,
    SqliteInvoiceRepository,
    SqliteMessageRepository,
    SqlitePatientRepository,
)


@pytest.fixture
def db():
    d = Database(":memory:")
    yield d
    d.close()


@pytest.fixture
def ids(db):
    p = SqlitePatientRepository(db).add(
        Patient(name="Karim Uddin", dob=date(1990, 5, 1), phone="01711000001"))
    d = SqliteDoctorRepository(db).add(
        Doctor(name="Ayesha Rahman", specialisation="GP", base_fee=500,
               working_hours={0: (time(9), time(12))}))
    return p.id, d.id


def appt(ids, hour=9, minute=0, day=7):
    start = datetime(2030, 1, day, hour, minute)
    return Appointment(patient_id=ids[0], doctor_id=ids[1], start=start,
                       end=start.replace(minute=minute + 30) if minute < 30
                       else start.replace(hour=hour + 1, minute=0))


def test_patient_round_trip_and_search(db):
    repo = SqlitePatientRepository(db)
    p = repo.add(Patient(name="Sadia Islam", dob=date(1994, 7, 30), phone="01811000002",
                         email="s@example.com", has_insurance=True, preferred_channel="email"))
    repo.add(Patient(name="Rafi Ahmed", dob=date(2012, 11, 5), phone="01911000003"))
    assert repo.get(p.id) == p
    assert [x.name for x in repo.search("sadia")] == ["Sadia Islam"]
    assert [x.name for x in repo.search("0191")] == ["Rafi Ahmed"]
    p.phone = "01811999999"
    repo.update(p)
    assert repo.get(p.id).phone == "01811999999"
    assert len(repo.list_all()) == 2
    assert repo.get(999) is None


def test_doctor_hours_and_leave_round_trip(db):
    repo = SqliteDoctorRepository(db)
    d = repo.add(Doctor(name="Tanvir Hasan", specialisation="Cardiology", base_fee=1200,
                        working_hours={0: (time(14), time(18)), 2: (time(9), time(11, 30))}))
    repo.add_leave(d.id, date(2030, 1, 7))
    repo.add_leave(d.id, date(2030, 1, 7))  # idempotent
    loaded = repo.get(d.id)
    assert loaded.working_hours == d.working_hours
    assert loaded.leave_days == {date(2030, 1, 7)}
    loaded.working_hours = {4: (time(8), time(10))}
    loaded.base_fee = 1500
    repo.update(loaded)
    again = repo.get(d.id)
    assert again.working_hours == {4: (time(8), time(10))} and again.base_fee == 1500
    assert [x.name for x in repo.list_all()] == ["Tanvir Hasan"]
    assert repo.get(42) is None


def test_double_booking_rejected_by_unique_index(db, ids):
    repo = SqliteAppointmentRepository(db)
    repo.add(appt(ids))
    with pytest.raises(SlotUnavailableError):
        repo.add(appt(ids))
    assert len(repo.list_for_doctor_on(ids[1], date(2030, 1, 7))) == 1


def test_cancelled_slot_can_be_rebooked(db, ids):
    repo = SqliteAppointmentRepository(db)
    first = repo.add(appt(ids))
    first.cancel()
    repo.update(first)
    second = repo.add(appt(ids))
    assert second.id != first.id
    statuses = {a.status for a in repo.list_on(date(2030, 1, 7))}
    assert statuses == {AppointmentStatus.CANCELLED, AppointmentStatus.SCHEDULED}


def test_reschedule_into_taken_slot_rejected(db, ids):
    repo = SqliteAppointmentRepository(db)
    repo.add(appt(ids, 9, 0))
    other = repo.add(appt(ids, 9, 30))
    other.reschedule(datetime(2030, 1, 7, 9, 0), datetime(2030, 1, 7, 9, 30))
    with pytest.raises(SlotUnavailableError):
        repo.update(other)
    assert repo.get(other.id).start == datetime(2030, 1, 7, 9, 30)  # rolled back


def test_unknown_patient_rejected_by_foreign_key(db, ids):
    bad = appt((999, ids[1]))
    with pytest.raises(ValidationError):
        SqliteAppointmentRepository(db).add(bad)


def test_list_for_day_excludes_other_days(db, ids):
    repo = SqliteAppointmentRepository(db)
    repo.add(appt(ids, day=7))
    repo.add(appt(ids, day=8))
    assert len(repo.list_on(date(2030, 1, 7))) == 1
    assert repo.get(12345) is None


def test_invoice_round_trip_and_uniqueness(db, ids):
    a = SqliteAppointmentRepository(db).add(appt(ids))
    repo = SqliteInvoiceRepository(db)
    inv = repo.add(Invoice(appointment_id=a.id, base_fee=500, amount=350, pricing_rule="senior"))
    with pytest.raises(ValidationError):
        repo.add(Invoice(appointment_id=a.id, base_fee=500, amount=500, pricing_rule="standard"))
    inv.mark_paid("SIM-1")
    repo.update(inv)
    loaded = repo.get_by_appointment(a.id)
    assert loaded.paid and loaded.payment_ref == "SIM-1" and loaded.amount == 350
    assert repo.get(inv.id).id == inv.id and len(repo.list_all()) == 1
    assert repo.get(99) is None and repo.get_by_appointment(99) is None


def test_messages_newest_first(db):
    repo = SqliteMessageRepository(db)
    repo.add(Message("sms", "0171", "first"))
    repo.add(Message("email", "a@b.c", "second"))
    assert [m.body for m in repo.list_recent()] == ["second", "first"]
    assert len(repo.list_recent(limit=1)) == 1


def test_transaction_rolls_back_on_error(db):
    with pytest.raises(RuntimeError):
        with db.transaction() as conn:
            conn.execute("INSERT INTO messages (channel, recipient, body, sent_at)"
                         " VALUES ('sms', 'x', 'y', 'z')")
            raise RuntimeError("crash in the middle")
    assert db.query("SELECT COUNT(*) AS n FROM messages")[0]["n"] == 0


def test_file_database_persists(tmp_path):
    path = str(tmp_path / "sub" / "clinic.db")
    d1 = Database(path)
    SqliteMessageRepository(d1).add(Message("sms", "0171", "kept"))
    d1.close()
    d2 = Database(path)
    assert SqliteMessageRepository(d2).list_recent()[0].body == "kept"
    d2.close()
