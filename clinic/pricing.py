"""M4 Billing rules - STRATEGY pattern (behavioural).

Each pricing rule is its own class with one ``calculate`` method. The
``BillingService`` (context) is given a strategy at runtime, or picks the
cheapest rule that applies to the patient.

Adding a rule (e.g. student discount) = one new class decorated with
``@register_strategy``. No existing class is edited (NFR5).
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date
from typing import Dict, List, Optional, Tuple, Type

from .models import Patient, ValidationError


def _money(value: float) -> float:
    return round(value + 1e-9, 2)


class PricingStrategy(ABC):
    name = ""
    label = ""

    @abstractmethod
    def calculate(self, fee: float, patient: Patient, today: Optional[date] = None) -> float:
        """Return the amount the patient pays for a visit with base ``fee``."""


_STRATEGIES: Dict[str, Type[PricingStrategy]] = {}


def register_strategy(cls: Type[PricingStrategy]) -> Type[PricingStrategy]:
    """Class decorator: make a pricing rule selectable by its ``name``."""
    if not cls.name:
        raise ValueError("Pricing strategies need a non-empty name")
    _STRATEGIES[cls.name] = cls
    return cls


@register_strategy
class StandardPricing(PricingStrategy):
    name = "standard"
    label = "Standard (full fee)"

    def calculate(self, fee: float, patient: Patient, today: Optional[date] = None) -> float:
        return _money(fee)


@register_strategy
class InsurancePricing(PricingStrategy):
    """Insured patients pay only the co-pay share."""

    name = "insurance"
    label = "Insurance co-pay (20%)"

    def __init__(self, copay_rate: float = 0.20) -> None:
        if not 0 <= copay_rate <= 1:
            raise ValueError("copay_rate must be between 0 and 1")
        self.copay_rate = copay_rate

    def calculate(self, fee: float, patient: Patient, today: Optional[date] = None) -> float:
        return _money(fee * self.copay_rate if patient.has_insurance else fee)


@register_strategy
class SeniorPricing(PricingStrategy):
    """Patients aged 60+ get a discount."""

    name = "senior"
    label = "Senior discount (30%)"

    def __init__(self, discount: float = 0.30) -> None:
        if not 0 <= discount <= 1:
            raise ValueError("discount must be between 0 and 1")
        self.discount = discount

    def calculate(self, fee: float, patient: Patient, today: Optional[date] = None) -> float:
        return _money(fee * (1 - self.discount) if patient.is_senior(today) else fee)


def get_strategy(name: str) -> PricingStrategy:
    try:
        return _STRATEGIES[name]()
    except KeyError:
        raise ValidationError(f"Unknown pricing rule: {name!r}") from None


def available_strategies() -> List[Tuple[str, str]]:
    return [(name, cls.label) for name, cls in sorted(_STRATEGIES.items())]


def cheapest_strategy(fee: float, patient: Patient,
                      today: Optional[date] = None) -> PricingStrategy:
    """Pick the registered rule that gives the patient the lowest price.

    Ties go to the first rule in name order, so the result is deterministic.
    """
    candidates = [cls() for _, cls in sorted(_STRATEGIES.items())]
    return min(candidates, key=lambda s: s.calculate(fee, patient, today))
