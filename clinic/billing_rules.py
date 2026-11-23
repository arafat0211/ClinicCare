"""M4 Billing - first idea: one function with an if/elif chain (rejected in review)."""
from datetime import date

from .models import Patient


def calculate_amount(fee: float, patient: Patient, rule: str, today: date) -> float:
    if rule == "standard":
        return round(fee, 2)
    elif rule == "insurance":
        return round(fee * 0.2, 2) if patient.has_insurance else round(fee, 2)
    elif rule == "senior":
        return round(fee * 0.7, 2) if patient.is_senior(today) else round(fee, 2)
    raise ValueError(f"Unknown pricing rule: {rule}")
