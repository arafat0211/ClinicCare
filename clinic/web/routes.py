"""HTTP routes for the five modules."""
from __future__ import annotations

from datetime import date
from functools import wraps

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

from ..container import Container
from ..models import AppointmentStatus, DomainError
from ..notifications import available_channels
from ..parsing import parse_date
from ..pricing import available_strategies, get_strategy
from ..services.doctors import leave_days_sorted, uniform_hours

bp = Blueprint("clinic", __name__)

WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def clinic() -> Container:
    return current_app.extensions["clinic"]


def handles_domain_errors(fallback_endpoint: str):
    """Turn a business-rule error into a flash message instead of a 500 page."""

    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            try:
                return view(*args, **kwargs)
            except DomainError as exc:
                flash(str(exc), "error")
                return redirect(request.referrer or url_for(fallback_endpoint))

        return wrapper

    return decorator


def _lookups():
    c = clinic()
    return ({p.id: p for p in c.patients.list_all()}, {d.id: d for d in c.doctors.list_all()})


def _selected_day() -> date:
    raw = request.args.get("day")
    try:
        return parse_date(raw) if raw else date.today()
    except DomainError:
        flash(f"Invalid date {raw!r}; showing today", "error")
        return date.today()


# --------------------------------------------------------------------------- dashboard
@bp.get("/")
def dashboard():
    day = _selected_day()
    patients, doctors = _lookups()
    return render_template("dashboard.html", day=day, patients=patients, doctors=doctors,
                           appointments=clinic().appointments.list_on(day),
                           Status=AppointmentStatus)


# --------------------------------------------------------------------------- M1 patients
@bp.get("/patients")
def patients():
    q = request.args.get("q", "")
    return render_template("patients.html", patients=clinic().patients.search(q), q=q,
                           channels=available_channels())


@bp.post("/patients")
@handles_domain_errors("clinic.patients")
def register_patient():
    f = request.form
    patient = clinic().patients.register(
        name=f.get("name", ""), dob=f.get("dob", ""), phone=f.get("phone", ""),
        email=f.get("email", ""), has_insurance=bool(f.get("has_insurance")),
        preferred_channel=f.get("preferred_channel", "sms"),
    )
    flash(f"Registered {patient.name} (ID {patient.id})", "ok")
    return redirect(url_for("clinic.patients"))


@bp.route("/patients/<int:patient_id>/edit", methods=["GET", "POST"])
@handles_domain_errors("clinic.patients")
def edit_patient(patient_id: int):
    service = clinic().patients
    if request.method == "POST":
        f = request.form
        service.edit(patient_id, name=f.get("name", ""), dob=f.get("dob", ""),
                     phone=f.get("phone", ""), email=f.get("email", ""),
                     has_insurance=bool(f.get("has_insurance")),
                     preferred_channel=f.get("preferred_channel", "sms"))
        flash("Patient updated", "ok")
        return redirect(url_for("clinic.patients"))
    return render_template("patient_edit.html", patient=service.get(patient_id),
                           channels=available_channels())


# --------------------------------------------------------------------------- M2 doctors
@bp.get("/doctors")
def doctors():
    return render_template("doctors.html", doctors=clinic().doctors.list_all(),
                           weekday_names=WEEKDAY_NAMES, leave_days_sorted=leave_days_sorted)


@bp.post("/doctors")
@handles_domain_errors("clinic.doctors")
def add_doctor():
    f = request.form
    weekdays = [int(w) for w in f.getlist("weekdays")]
    doctor = clinic().doctors.add_doctor(
        name=f.get("name", ""), specialisation=f.get("specialisation", ""),
        base_fee=f.get("base_fee", ""),
        working_hours=uniform_hours(weekdays, f.get("start", "09:00"), f.get("end", "17:00")),
    )
    flash(f"Added Dr. {doctor.name}", "ok")
    return redirect(url_for("clinic.doctors"))


@bp.post("/doctors/<int:doctor_id>/leave")
@handles_domain_errors("clinic.doctors")
def record_leave(doctor_id: int):
    doctor = clinic().doctors.record_leave(doctor_id, request.form.get("day", ""))
    flash(f"Leave recorded for Dr. {doctor.name}", "ok")
    return redirect(url_for("clinic.doctors"))


# --------------------------------------------------------------------------- M3 appointments
@bp.get("/book")
@handles_domain_errors("clinic.dashboard")
def book_form():
    c = clinic()
    patient_id = request.args.get("patient_id", type=int)
    doctor_id = request.args.get("doctor_id", type=int)
    day = _selected_day()
    slots = c.appointments.free_slots(doctor_id, day) if doctor_id else None
    return render_template("book.html", patients=c.patients.list_all(),
                           doctors=c.doctors.list_all(), patient_id=patient_id,
                           doctor_id=doctor_id, day=day, slots=slots)


@bp.post("/book")
@handles_domain_errors("clinic.book_form")
def book():
    f = request.form
    appt = clinic().appointments.book(int(f["patient_id"]), int(f["doctor_id"]), f["start"])
    flash(f"Booked appointment #{appt.id} at {appt.start:%d %b %H:%M}", "ok")
    return redirect(url_for("clinic.dashboard", day=appt.start.date().isoformat()))


@bp.route("/appointments/<int:appointment_id>/reschedule", methods=["GET", "POST"])
@handles_domain_errors("clinic.dashboard")
def reschedule(appointment_id: int):
    service = clinic().appointments
    appt = service.get(appointment_id)
    if request.method == "POST":
        appt = service.reschedule(appointment_id, request.form["start"])
        flash(f"Appointment #{appt.id} moved to {appt.start:%d %b %H:%M}", "ok")
        return redirect(url_for("clinic.dashboard", day=appt.start.date().isoformat()))
    day = _selected_day() if request.args.get("day") else appt.start.date()
    patients, doctors = _lookups()
    return render_template("reschedule.html", appt=appt, day=day,
                           slots=service.free_slots(appt.doctor_id, day),
                           patient=patients.get(appt.patient_id),
                           doctor=doctors.get(appt.doctor_id))


@bp.post("/appointments/<int:appointment_id>/<action>")
@handles_domain_errors("clinic.dashboard")
def change_status(appointment_id: int, action: str):
    service = clinic().appointments
    if action == "cancel":
        appt = service.cancel(appointment_id)
    elif action == "complete":
        appt = service.complete(appointment_id)
    else:
        return ("Unknown action", 404)
    flash(f"Appointment #{appt.id} is now {appt.status.value.lower()}", "ok")
    return redirect(url_for("clinic.dashboard", day=appt.start.date().isoformat()))


# --------------------------------------------------------------------------- M4 billing
@bp.get("/invoices")
def invoices():
    c = clinic()
    patients, doctors = _lookups()
    rows = []
    for inv in c.billing.list_all():
        appt = c.appointments.get(inv.appointment_id)
        rows.append((inv, appt, patients.get(appt.patient_id), doctors.get(appt.doctor_id)))
    return render_template("invoices.html", rows=rows, strategies=available_strategies())


@bp.post("/invoices/<int:invoice_id>/pay")
@handles_domain_errors("clinic.invoices")
def pay_invoice(invoice_id: int):
    inv = clinic().billing.record_payment(invoice_id)
    flash(f"Invoice #{inv.id} paid (ref {inv.payment_ref})", "ok")
    return redirect(url_for("clinic.invoices"))


@bp.post("/invoices/<int:invoice_id>/reprice")
@handles_domain_errors("clinic.invoices")
def reprice_invoice(invoice_id: int):
    inv = clinic().billing.reprice(invoice_id, get_strategy(request.form.get("strategy", "")))
    flash(f"Invoice #{inv.id} repriced with '{inv.pricing_rule}' rule", "ok")
    return redirect(url_for("clinic.invoices"))


# --------------------------------------------------------------------------- M5 notifications
@bp.get("/outbox")
def outbox():
    return render_template("outbox.html", messages=clinic().outbox.list_recent(100))
