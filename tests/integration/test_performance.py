"""NFR1: slot search and booking < 1 s with 10,000 stored appointments."""
import time as timer
from datetime import datetime, timedelta

from clinic.services.doctors import uniform_hours


def test_slot_search_and_booking_fast_with_10k_rows(container):
    c = container
    doctors = [c.doctors.add_doctor(f"Doctor {i:02d}", "GP", 500,
                                    uniform_hours(range(7), "08:00", "20:00")) for i in range(10)]
    patient = c.patients.register("Load Test", "1990-01-01", "01700000000")

    rows = []
    start = datetime(2030, 2, 1, 8, 0)
    for n in range(10_000):
        doctor = doctors[n % 10]
        slot = start + timedelta(days=(n // 10) // 20, minutes=30 * ((n // 10) % 20))
        rows.append((patient.id, doctor.id, slot.isoformat(),
                     (slot + timedelta(minutes=30)).isoformat(), "SCHEDULED"))
    with c.db.transaction() as conn:
        conn.executemany("INSERT INTO appointments (patient_id, doctor_id, start_at, end_at,"
                         " status) VALUES (?, ?, ?, ?, ?)", rows)
    assert c.db.query("SELECT COUNT(*) AS n FROM appointments")[0]["n"] == 10_000

    t0 = timer.perf_counter()
    slots = c.appointments.free_slots(doctors[0].id, "2030-02-10")
    c.appointments.book(patient.id, doctors[0].id, slots[0])
    elapsed = timer.perf_counter() - t0
    assert elapsed < 1.0, f"took {elapsed:.3f}s"
