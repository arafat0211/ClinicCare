"""Strategy pattern: each pricing rule tested on its own."""
from datetime import date

import pytest

from clinic import pricing
from clinic.models import Patient, ValidationError
from clinic.pricing import (
    InsurancePricing,
    PricingStrategy,
    SeniorPricing,
    StandardPricing,
    available_strategies,
    cheapest_strategy,
    get_strategy,
    register_strategy,
)

VISIT = date(2030, 1, 7)


def make(dob=date(1990, 1, 1), insured=False):
    return Patient(name="Test Patient", dob=dob, phone="0171000000", has_insurance=insured)


def test_standard_charges_full_fee():
    assert StandardPricing().calculate(500, make()) == 500


@pytest.mark.parametrize("insured,expected", [(True, 100.0), (False, 500.0)])
def test_insurance_copay(insured, expected):
    assert InsurancePricing().calculate(500, make(insured=insured), VISIT) == expected


def test_insurance_custom_rate_and_rounding():
    assert InsurancePricing(copay_rate=0.15).calculate(333.33, make(insured=True)) == 50.0


@pytest.mark.parametrize("dob,expected", [(date(1960, 1, 1), 350.0), (date(1990, 1, 1), 500.0)])
def test_senior_discount(dob, expected):
    assert SeniorPricing().calculate(500, make(dob=dob), VISIT) == expected


@pytest.mark.parametrize("cls,kwargs", [
    (InsurancePricing, {"copay_rate": 1.5}), (SeniorPricing, {"discount": -0.1}),
])
def test_invalid_rates_rejected(cls, kwargs):
    with pytest.raises(ValueError):
        cls(**kwargs)


def test_lookup_by_name():
    assert isinstance(get_strategy("senior"), SeniorPricing)
    with pytest.raises(ValidationError):
        get_strategy("nope")
    names = [name for name, _ in available_strategies()]
    assert {"standard", "insurance", "senior"} <= set(names)


def test_cheapest_picks_best_rule_for_patient():
    assert cheapest_strategy(500, make(insured=True), VISIT).name == "insurance"
    assert cheapest_strategy(500, make(dob=date(1950, 1, 1)), VISIT).name == "senior"
    # nobody qualifies -> all equal -> deterministic first by name
    assert cheapest_strategy(500, make(), VISIT).calculate(500, make()) == 500


@pytest.fixture
def student_rule():
    """NFR5 demo: a new rule is added without editing any existing class."""

    @register_strategy
    class StudentPricing(PricingStrategy):
        name = "student"
        label = "Student (50%)"

        def calculate(self, fee, patient, today=None):
            return round(fee * 0.5, 2) if patient.age_on(today or VISIT) < 25 else fee

    yield StudentPricing
    pricing._STRATEGIES.pop("student", None)


def test_new_rule_plugs_in_without_edits(student_rule):
    young = make(dob=date(2010, 1, 1))
    assert get_strategy("student").calculate(500, young, VISIT) == 250
    assert cheapest_strategy(500, young, VISIT).name == "student"


def test_rule_without_name_is_refused():
    class Nameless(PricingStrategy):
        def calculate(self, fee, patient, today=None):
            return fee

    with pytest.raises(ValueError):
        register_strategy(Nameless)
