"""M1 Patients: register, edit and search (FR1, US1)."""
from __future__ import annotations

import re
from datetime import date
from typing import Iterable, List, Optional

from ..models import NotFoundError, Patient, ValidationError
from ..parsing import DateLike, parse_date
from ..repositories import PatientRepository

_PHONE_RE = re.compile(r"^\+?\d{7,15}$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_EDITABLE = {"name", "dob", "phone", "email", "has_insurance", "preferred_channel"}
DEFAULT_CHANNELS = ("email", "sms")


def normalise_phone(phone: str) -> str:
    return re.sub(r"[\s\-()]", "", phone or "")


class PatientService:
    def __init__(self, repo: PatientRepository,
                 channels: Optional[Iterable[str]] = None) -> None:
        self.repo = repo
        self.channels = tuple(channels or DEFAULT_CHANNELS)

    def register(self, name: str, dob: DateLike, phone: str, email: str = "",
                 has_insurance: bool = False, preferred_channel: str = "sms") -> Patient:
        patient = Patient(
            name=(name or "").strip(),
            dob=parse_date(dob, "date of birth"),
            phone=normalise_phone(phone),
            email=(email or "").strip(),
            has_insurance=bool(has_insurance),
            preferred_channel=preferred_channel,
        )
        self._validate(patient)
        return self.repo.add(patient)

    def edit(self, patient_id: int, **changes) -> Patient:
        unknown = set(changes) - _EDITABLE
        if unknown:
            raise ValidationError(f"Cannot edit field(s): {', '.join(sorted(unknown))}")
        patient = self.get(patient_id)
        for key, value in changes.items():
            if key == "dob":
                value = parse_date(value, "date of birth")
            elif key == "phone":
                value = normalise_phone(value)
            elif key in ("name", "email"):
                value = (value or "").strip()
            elif key == "has_insurance":
                value = bool(value)
            setattr(patient, key, value)
        self._validate(patient)
        self.repo.update(patient)
        return patient

    def search(self, text: Optional[str]) -> List[Patient]:
        text = (text or "").strip()
        if not text:
            return self.repo.list_all()
        return self.repo.search(normalise_phone(text) if text[0] in "+0123456789" else text)

    def get(self, patient_id: int) -> Patient:
        patient = self.repo.get(patient_id)
        if patient is None:
            raise NotFoundError(f"Patient {patient_id} not found")
        return patient

    def list_all(self) -> List[Patient]:
        return self.repo.list_all()

    def _validate(self, patient: Patient) -> None:
        if len(patient.name) < 2:
            raise ValidationError("Name must have at least 2 characters")
        if patient.dob > date.today():
            raise ValidationError("Date of birth cannot be in the future")
        if not _PHONE_RE.match(patient.phone):
            raise ValidationError("Phone must have 7-15 digits (optional leading +)")
        if patient.email and not _EMAIL_RE.match(patient.email):
            raise ValidationError("Email address is not valid")
        if patient.preferred_channel not in self.channels:
            raise ValidationError(f"Unknown channel: {patient.preferred_channel!r}")
        if patient.preferred_channel == "email" and not patient.email:
            raise ValidationError("Email is required when the preferred channel is email")
