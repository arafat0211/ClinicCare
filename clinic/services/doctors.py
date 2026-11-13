"""M2 Doctors and schedules: add doctors, weekly hours, leave (FR2, US3)."""
from __future__ import annotations

from datetime import date
from typing import Iterable, List, Mapping, Optional, Tuple

from ..models import AppointmentStatus, Doctor, NotFoundError, ValidationError, WorkingHours
from ..parsing import DateLike, TimeLike, parse_date, parse_time
from ..repositories import AppointmentRepository, DoctorRepository

RawHours = Mapping[int, Tuple[TimeLike, TimeLike]]


def uniform_hours(weekdays: Iterable[int], start: TimeLike, end: TimeLike) -> WorkingHours:
    """Same opening hours on each of ``weekdays`` (0 = Monday)."""
    s, e = parse_time(start, "start time"), parse_time(end, "end time")
    return {int(wd): (s, e) for wd in weekdays}


class DoctorService:
    def __init__(self, repo: DoctorRepository,
                 appointments: Optional[AppointmentRepository] = None) -> None:
        self.repo = repo
        self.appointments = appointments

    def add_doctor(self, name: str, specialisation: str, base_fee: float,
                   working_hours: Optional[RawHours] = None) -> Doctor:
        doctor = Doctor(
            name=(name or "").strip(),
            specialisation=(specialisation or "").strip(),
            base_fee=self._fee(base_fee),
            working_hours=self._hours(working_hours or {}),
        )
        if len(doctor.name) < 2:
            raise ValidationError("Name must have at least 2 characters")
        if not doctor.specialisation:
            raise ValidationError("Specialisation is required")
        return self.repo.add(doctor)

    def set_working_hours(self, doctor_id: int, working_hours: RawHours) -> Doctor:
        doctor = self.get(doctor_id)
        doctor.working_hours = self._hours(working_hours)
        self.repo.update(doctor)
        return doctor

    def set_fee(self, doctor_id: int, base_fee: float) -> Doctor:
        doctor = self.get(doctor_id)
        doctor.base_fee = self._fee(base_fee)
        self.repo.update(doctor)
        return doctor

    def record_leave(self, doctor_id: int, day: DateLike) -> Doctor:
        doctor = self.get(doctor_id)
        leave_day = parse_date(day, "leave date")
        if self.appointments is not None:
            booked = [a for a in self.appointments.list_for_doctor_on(doctor_id, leave_day)
                      if a.status is AppointmentStatus.SCHEDULED]
            if booked:
                raise ValidationError(
                    f"Dr. {doctor.name} has {len(booked)} appointment(s) on {leave_day};"
                    " reschedule or cancel them first"
                )
        self.repo.add_leave(doctor_id, leave_day)
        doctor.leave_days.add(leave_day)
        return doctor

    def get(self, doctor_id: int) -> Doctor:
        doctor = self.repo.get(doctor_id)
        if doctor is None:
            raise NotFoundError(f"Doctor {doctor_id} not found")
        return doctor

    def list_all(self) -> List[Doctor]:
        return self.repo.list_all()

    @staticmethod
    def _fee(value) -> float:
        try:
            fee = float(value)
        except (TypeError, ValueError):
            raise ValidationError(f"Fee must be a number, got {value!r}") from None
        if fee < 0:
            raise ValidationError("Fee cannot be negative")
        return round(fee, 2)

    @staticmethod
    def _hours(raw: RawHours) -> WorkingHours:
        hours: WorkingHours = {}
        for weekday, (start, end) in raw.items():
            wd = int(weekday)
            if not 0 <= wd <= 6:
                raise ValidationError(f"Weekday must be 0-6, got {weekday}")
            s, e = parse_time(start, "start time"), parse_time(end, "end time")
            if s >= e:
                raise ValidationError("Working hours must end after they start")
            hours[wd] = (s, e)
        return hours


def leave_days_sorted(doctor: Doctor, from_day: Optional[date] = None) -> List[date]:
    from_day = from_day or date.min
    return sorted(d for d in doctor.leave_days if d >= from_day)
