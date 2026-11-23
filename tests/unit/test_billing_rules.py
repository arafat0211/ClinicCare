from datetime import date

import pytest

from clinic.billing_rules import calculate_amount
from clinic.models import Patient

P = Patient(name="Old Man", dob=date(1950, 1, 1), phone="01711000000", has_insurance=True)


@pytest.mark.parametrize("rule,expected", [("standard", 500), ("insurance", 100), ("senior", 350)])
def test_rules(rule, expected):
    assert calculate_amount(500, P, rule, date(2030, 1, 1)) == expected


def test_unknown_rule():
    with pytest.raises(ValueError):
        calculate_amount(500, P, "student", date(2030, 1, 1))
