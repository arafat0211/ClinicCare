"""M3 Appointments: free slots, book, reschedule, cancel, complete (FR3, US2).

This service is the SUBJECT of the Observer pattern.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Callable, List

from ..models import (
    Appointment,
    AppointmentStatus,
    Doctor,
    NotFoundError,
    Patient,
    SlotUnavailableError,
)
from ..observers import AppointmentEvent, AppointmentEventType, AppointmentObserver
from ..parsing import DateLike, DateTimeLike, parse_date, parse_datetime
from ..repositories import AppointmentRepository, DoctorRepository, PatientRepository

log = logging.getLogger(__name__)

DEFAULT_SLOT_MINUTES = 30


class AppointmentService:
    def __init__(self, appointments: AppointmentRepository, doctors: DoctorRepository,
                 patients: PatientRepository, slot_minutes: int = DEFAULT_SLOT_MINUTES,
                 clock: Callable[[], datetime] = datetime.now) -> None:
        if slot_minutes <= 0:
            raise ValueError("slot_minutes must be positive")
        self.appointments = appointments
        self.doctors = doctors
        self.patients = patients
        self.slot = timedelta(minutes=slot_minutes)
        self.clock = clock
        self._observers: List[AppointmentObserver] = []

    # ------------------------------------------------------------------ observer
    def attach(self, observer: AppointmentObserver) -> None:
        if observer not in self._observers:
            self._observers.append(observer)

    def detach(self, observer: AppointmentObserver) -> None:
        if observer in self._observers:
            self._observers.remove(observer)

    def _notify(self, event: AppointmentEvent) -> None:
        # The appointment is already saved; a failing observer (e.g. SMS down)
        # must not undo it, so errors are logged and the next observer still runs.
        for observer in list(self._observers):
            try:
                observer.on_event(event)
            except Exception:  # noqa: BLE001 - deliberate isolation of observers
                log.exception("Observer %s failed for %s", type(observer).__name__, event.type)

    # ------------------------------------------------------------------ queries
    def free_slots(self, doctor_id: int, day: DateLike) -> List[datetime]:
        doctor = self._doctor(doctor_id)
        day = parse_date(day)
        hours = doctor.working_hours.get(day.weekday())
        if hours is None or doctor.is_on_leave(day):
            return []
        taken = {
            a.start for a in self.appointments.list_for_doctor_on(doctor_id, day)
            if a.status is not AppointmentStatus.CANCELLED
        }
        now = self.clock()
        slots: List[datetime] = []
        current = datetime.combine(day, hours[0])
        closes = datetime.combine(day, hours[1])
        while current + self.slot <= closes:
            if current not in taken and current > now:
                slots.append(current)
            current += self.slot
        return slots

    def get(self, appointment_id: int) -> Appointment:
        appointment = self.appointments.get(appointment_id)
        if appointment is None:
            raise NotFoundError(f"Appointment {appointment_id} not found")
        return appointment

    def list_on(self, day: DateLike) -> List[Appointment]:
        return self.appointments.list_on(parse_date(day))

    # ------------------------------------------------------------------ commands
    def book(self, patient_id: int, doctor_id: int, start: DateTimeLike) -> Appointment:
        patient = self._patient(patient_id)
        doctor = self._doctor(doctor_id)
        start = parse_datetime(start, "slot")
        end = start + self.slot
        self._check_slot(doctor, start, end)
        appointment = Appointment(patient_id=patient.id, doctor_id=doctor.id, start=start, end=end)
        # The UNIQUE(doctor_id, start_at) index is the final guard against two
        # receptionists booking the same slot at the same moment.
        self.appointments.add(appointment)
        self._notify(AppointmentEvent(AppointmentEventType.BOOKED, appointment, patient, doctor))
        return appointment

    def reschedule(self, appointment_id: int, new_start: DateTimeLike) -> Appointment:
        appointment = self.get(appointment_id)
        doctor = self._doctor(appointment.doctor_id)
        patient = self._patient(appointment.patient_id)
        new_start = parse_datetime(new_start, "new slot")
        new_end = new_start + self.slot
        previous = appointment.start
        appointment.reschedule(new_start, new_end)  # raises if not SCHEDULED
        self._check_slot(doctor, new_start, new_end)
        self.appointments.update(appointment)
        self._notify(AppointmentEvent(AppointmentEventType.RESCHEDULED, appointment, patient,
                                      doctor, previous_start=previous))
        return appointment

    def cancel(self, appointment_id: int) -> Appointment:
        return self._change_status(appointment_id, "cancel", AppointmentEventType.CANCELLED)

    def complete(self, appointment_id: int) -> Appointment:
        return self._change_status(appointment_id, "complete", AppointmentEventType.COMPLETED)

    # ------------------------------------------------------------------ helpers
    def _change_status(self, appointment_id: int, action: str,
                       event_type: AppointmentEventType) -> Appointment:
        appointment = self.get(appointment_id)
        getattr(appointment, action)()
        self.appointments.update(appointment)
        self._notify(AppointmentEvent(event_type, appointment,
                                      self._patient(appointment.patient_id),
                                      self._doctor(appointment.doctor_id)))
        return appointment

    def _check_slot(self, doctor: Doctor, start: datetime, end: datetime) -> None:
        if start <= self.clock():
            raise SlotUnavailableError("Cannot book a slot in the past")
        if doctor.is_on_leave(start.date()):
            raise SlotUnavailableError(f"Dr. {doctor.name} is on leave on {start.date()}")
        if not doctor.is_available(start, end):
            raise SlotUnavailableError(f"Dr. {doctor.name} is not working at {start:%H:%M}")
        opens = datetime.combine(start.date(), doctor.working_hours[start.weekday()][0])
        if (start - opens) % self.slot:
            minutes = int(self.slot.total_seconds() // 60)
            raise SlotUnavailableError(f"Start time must be on the {minutes}-minute slot grid")

    def _patient(self, patient_id: int) -> Patient:
        patient = self.patients.get(patient_id)
        if patient is None:
            raise NotFoundError(f"Patient {patient_id} not found")
        return patient

    def _doctor(self, doctor_id: int) -> Doctor:
        doctor = self.doctors.get(doctor_id)
        if doctor is None:
            raise NotFoundError(f"Doctor {doctor_id} not found")
        return doctor


def upcoming_days(start: date, count: int = 7) -> List[date]:
    return [start + timedelta(days=i) for i in range(count)]
