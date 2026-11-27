"""Web layer through Flask's test client (real services, in-memory DB)."""
import re

import pytest

from clinic.web import create_app


@pytest.fixture
def client(container):
    app = create_app(container=container, testing=True)
    return app.test_client()


@pytest.fixture
def seeded(container, client):
    container.doctors.add_doctor("Ayesha Rahman", "GP", 500,
                                 {wd: ("09:00", "12:00") for wd in range(5)})
    container.patients.register("Rahima Begum", "1950-01-01", "01711000002")
    return client


def text(resp):
    return resp.get_data(as_text=True)


def test_pages_render(seeded):
    for url in ["/", "/patients", "/doctors", "/book", "/invoices", "/outbox", "/health",
                "/?day=2030-01-07", "/?day=garbage"]:
        assert seeded.get(url).status_code == 200, url


def test_register_and_search_patient(client):
    r = client.post("/patients", data={"name": "Karim Uddin", "dob": "1990-05-01",
                                       "phone": "01711000001", "preferred_channel": "sms"},
                    follow_redirects=True)
    assert "Registered Karim Uddin" in text(r)
    assert "Karim Uddin" in text(client.get("/patients?q=karim"))
    assert "No patients found" in text(client.get("/patients?q=zzz"))


def test_invalid_patient_shows_error_not_500(client):
    r = client.post("/patients", data={"name": "K", "dob": "1990-05-01", "phone": "1"},
                    follow_redirects=True)
    assert r.status_code == 200 and "at least 2 characters" in text(r)


def test_edit_patient(seeded):
    assert seeded.get("/patients/1/edit").status_code == 200
    r = seeded.post("/patients/1/edit", data={"name": "Rahima B", "dob": "1950-01-01",
                                              "phone": "01711000002", "has_insurance": "1",
                                              "preferred_channel": "sms"},
                    follow_redirects=True)
    assert "Patient updated" in text(r) and "Rahima B" in text(r)
    assert "not found" in text(seeded.get("/patients/99/edit", follow_redirects=True))


def test_add_doctor_and_leave(client):
    r = client.post("/doctors", data={"name": "Tanvir Hasan", "specialisation": "Cardiology",
                                      "base_fee": "1200", "start": "14:00", "end": "18:00",
                                      "weekdays": ["0", "2"]}, follow_redirects=True)
    assert "Added Dr. Tanvir Hasan" in text(r) and "Mon 14:00" in text(r)
    r = client.post("/doctors/1/leave", data={"day": "2030-01-07"}, follow_redirects=True)
    assert "Leave recorded" in text(r)


def test_booking_flow_with_five_clicks(seeded):
    # click 1-4: choose patient, doctor, day, "Show free slots" (one GET)
    page = text(seeded.get("/book?patient_id=1&doctor_id=1&day=2030-01-07"))
    slots = re.findall(r'name="start" value="([^"]+)"', page)
    assert slots[0] == "2030-01-07T09:00:00"
    # click 5: the slot button books
    r = seeded.post("/book", data={"patient_id": "1", "doctor_id": "1", "start": slots[0]},
                    follow_redirects=True)
    assert "Booked appointment #1" in text(r)
    assert "confirmed" in text(seeded.get("/outbox"))
    # second booking of the same slot is rejected with a friendly message
    r = seeded.post("/book", data={"patient_id": "1", "doctor_id": "1", "start": slots[0]},
                    follow_redirects=True)
    assert "already has an appointment" in text(r)


def test_book_page_without_patient_or_slots(seeded):
    assert "Choose a patient first" in text(seeded.get("/book?doctor_id=1&day=2030-01-07"))
    assert "No free slots" in text(seeded.get("/book?patient_id=1&doctor_id=1&day=2030-01-13"))


def test_reschedule_complete_pay(seeded):
    seeded.post("/book", data={"patient_id": "1", "doctor_id": "1",
                               "start": "2030-01-07T09:00"})
    assert "09:30" in text(seeded.get("/appointments/1/reschedule"))
    assert seeded.get("/appointments/1/reschedule?day=2030-01-08").status_code == 200
    r = seeded.post("/appointments/1/reschedule", data={"start": "2030-01-08T10:00"},
                    follow_redirects=True)
    assert "moved to 08 Jan 10:00" in text(r)
    r = seeded.post("/appointments/1/complete", follow_redirects=True)
    assert "now completed" in text(r)
    page = text(seeded.get("/invoices"))
    assert "senior" in page and "350.00" in page
    r = seeded.post("/invoices/1/reprice", data={"strategy": "standard"}, follow_redirects=True)
    assert "repriced" in text(r) and "500.00" in text(r)
    r = seeded.post("/invoices/1/pay", follow_redirects=True)
    assert "paid (ref SIM-" in text(r)
    r = seeded.post("/invoices/1/pay", follow_redirects=True)
    assert "already paid" in text(r)


def test_cancel_and_unknown_action(seeded):
    seeded.post("/book", data={"patient_id": "1", "doctor_id": "1",
                               "start": "2030-01-07T09:00"})
    r = seeded.post("/appointments/1/cancel", follow_redirects=True)
    assert "now cancelled" in text(r)
    r = seeded.post("/appointments/1/cancel", follow_redirects=True)
    assert "Cannot change appointment" in text(r)
    assert seeded.post("/appointments/1/explode").status_code == 404


def test_create_app_from_path(tmp_path, monkeypatch):
    monkeypatch.setenv("CLINIC_DB", str(tmp_path / "web.db"))
    app = create_app()
    assert app.test_client().get("/health").get_json() == {"status": "ok"}
    app.extensions["clinic"].db.close()
