"""M4 Billing - repositories and the PAYMENT GATEWAY are mocked."""
from datetime import date, datetime
from unittest.mock import create_autospec

import pytest

from clinic.models import Appointment, Invoice, NotFoundError, PaymentError, ValidationError
from clinic.pricing import InsurancePricing, StandardPricing
from clinic.repositories import (
    AppointmentRepository,
    DoctorRepository,
    InvoiceRepository,
    PatientRepository,
)
from clinic.services.billing import BillingService, PaymentGateway, SimulatedPaymentGateway


@pytest.fixture
def completed():
    a = Appointment(id=5, patient_id=1, doctor_id=10, start=datetime(2030, 1, 7, 9),
                    end=datetime(2030, 1, 7, 9, 30))
    a.complete()
    return a


@pytest.fixture
def mocks(patient, doctor, completed):
    invoices = create_autospec(InvoiceRepository, instance=True)
    invoices.get_by_appointment.return_value = None
    invoices.add.side_effect = lambda i: (setattr(i, "id", 3), i)[1]
    appts = create_autospec(AppointmentRepository, instance=True)
    appts.get.return_value = completed
    patients = create_autospec(PatientRepository, instance=True)
    patients.get.return_value = patient
    doctors = create_autospec(DoctorRepository, instance=True)
    doctors.get.return_value = doctor
    gateway = create_autospec(PaymentGateway, instance=True)
    gateway.charge.return_value = "TX-123"
    return invoices, appts, patients, doctors, gateway


@pytest.fixture
def billing(mocks):
    return BillingService(*mocks)


def test_invoice_uses_cheapest_rule_by_default(billing, mocks, patient):
    patient.has_insurance = True
    inv = billing.create_invoice(5)
    assert (inv.id, inv.amount, inv.pricing_rule, inv.base_fee) == (3, 100.0, "insurance", 500.0)
    mocks[0].add.assert_called_once_with(inv)


def test_strategy_set_at_runtime_wins(billing, patient):
    patient.has_insurance = True
    billing.set_strategy(StandardPricing())
    assert billing.create_invoice(5).amount == 500.0


def test_strategy_argument_wins_over_default(billing, patient):
    patient.has_insurance = True
    billing.set_strategy(StandardPricing())
    assert billing.create_invoice(5, strategy=InsurancePricing()).amount == 100.0


def test_senior_rule_uses_visit_date(billing, senior_patient, mocks):
    mocks[2].get.return_value = senior_patient
    assert billing.create_invoice(5).pricing_rule == "senior"


def test_only_completed_visits_are_billed(billing, mocks, completed):
    completed.status = completed.status.SCHEDULED
    with pytest.raises(ValidationError, match="completed"):
        billing.create_invoice(5)


def test_no_duplicate_invoice(billing, mocks):
    mocks[0].get_by_appointment.return_value = Invoice(5, 500, 500, "standard", id=1)
    with pytest.raises(ValidationError, match="already"):
        billing.create_invoice(5)


@pytest.mark.parametrize("which", [1, 2])
def test_missing_records(billing, mocks, which):
    mocks[which].get.return_value = None
    with pytest.raises(NotFoundError):
        billing.create_invoice(5)


def test_record_payment_charges_gateway(billing, mocks):
    mocks[0].get.return_value = Invoice(5, 500, 350.0, "senior", id=3)
    inv = billing.record_payment(3)
    mocks[4].charge.assert_called_once_with(350.0, "INV-3")
    assert inv.paid and inv.payment_ref == "TX-123"
    mocks[0].update.assert_called_once_with(inv)


def test_failed_payment_leaves_invoice_unpaid(billing, mocks):
    inv = Invoice(5, 500, 500, "standard", id=3)
    mocks[0].get.return_value = inv
    mocks[4].charge.side_effect = PaymentError("card declined")
    with pytest.raises(PaymentError):
        billing.record_payment(3)
    assert not inv.paid
    mocks[0].update.assert_not_called()


def test_zero_amount_skips_gateway(billing, mocks):
    mocks[0].get.return_value = Invoice(5, 0, 0, "standard", id=3)
    assert billing.record_payment(3).payment_ref == "NO-CHARGE"
    mocks[4].charge.assert_not_called()


def test_cannot_pay_twice(billing, mocks):
    mocks[0].get.return_value = Invoice(5, 500, 500, "standard", paid=True, id=3)
    with pytest.raises(PaymentError):
        billing.record_payment(3)
    mocks[4].charge.assert_not_called()


def test_reprice_unpaid_invoice(billing, mocks, patient):
    patient.has_insurance = True
    mocks[0].get.return_value = Invoice(5, 500, 500, "standard", id=3)
    inv = billing.reprice(3, InsurancePricing())
    assert (inv.amount, inv.pricing_rule) == (100.0, "insurance")


def test_reprice_paid_invoice_refused(billing, mocks):
    mocks[0].get.return_value = Invoice(5, 500, 500, "standard", paid=True, id=3)
    with pytest.raises(PaymentError):
        billing.reprice(3, InsurancePricing())


def test_get_and_list(billing, mocks):
    mocks[0].get.return_value = None
    with pytest.raises(NotFoundError):
        billing.get(1)
    mocks[0].list_all.return_value = []
    assert billing.list_all() == []


def test_simulated_gateway():
    gw = SimulatedPaymentGateway()
    assert gw.charge(10, "INV-1").startswith("SIM-")
    with pytest.raises(PaymentError):
        gw.charge(0, "INV-1")
    assert date(2030, 1, 7)
