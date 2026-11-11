"""M1 Patients - the repository (database) is mocked."""
from datetime import date, timedelta
from unittest.mock import create_autospec

import pytest

from clinic.models import NotFoundError, Patient, ValidationError
from clinic.repositories import PatientRepository
from clinic.services.patients import PatientService, normalise_phone


@pytest.fixture
def repo():
    r = create_autospec(PatientRepository, instance=True)
    r.add.side_effect = lambda p: (setattr(p, "id", 1), p)[1]
    return r


@pytest.fixture
def service(repo):
    return PatientService(repo)


def test_register_walk_in_with_minimum_data(service, repo):
    p = service.register("  Karim Uddin ", "1990-05-01", "017-1100 0001")
    assert (p.id, p.name, p.phone, p.dob) == (1, "Karim Uddin", "01711000001", date(1990, 5, 1))
    assert p.preferred_channel == "sms"
    repo.add.assert_called_once()


@pytest.mark.parametrize("kwargs,message", [
    ({"name": "K"}, "Name"),
    ({"phone": "123"}, "Phone"),
    ({"dob": (date.today() + timedelta(days=1)).isoformat()}, "future"),
    ({"dob": "31/12/1990"}, "date of birth"),
    ({"email": "bad"}, "Email"),
    ({"preferred_channel": "pigeon"}, "channel"),
    ({"preferred_channel": "email"}, "required"),
])
def test_register_rejects_invalid_input(service, repo, kwargs, message):
    data = {"name": "Karim Uddin", "dob": "1990-05-01", "phone": "01711000001"}
    data.update(kwargs)
    with pytest.raises(ValidationError, match=message):
        service.register(**data)
    repo.add.assert_not_called()


def test_edit_updates_and_saves(service, repo, patient):
    repo.get.return_value = patient
    updated = service.edit(1, phone="+880 1711 000009", has_insurance=1, dob="1991-01-01")
    assert updated.phone == "+8801711000009" and updated.has_insurance is True
    assert updated.dob == date(1991, 1, 1)
    repo.update.assert_called_once_with(patient)


def test_edit_rejects_unknown_fields(service, repo):
    with pytest.raises(ValidationError, match="id"):
        service.edit(1, id=99)
    repo.update.assert_not_called()


def test_edit_validates(service, repo, patient):
    repo.get.return_value = patient
    with pytest.raises(ValidationError):
        service.edit(1, name=" ")
    repo.update.assert_not_called()


def test_get_missing_raises(service, repo):
    repo.get.return_value = None
    with pytest.raises(NotFoundError):
        service.get(42)


def test_search_by_phone_normalises_input(service, repo):
    service.search(" 0171-1000 ")
    repo.search.assert_called_once_with("01711000")


def test_search_by_name_and_empty_query(service, repo):
    service.search("kar")
    repo.search.assert_called_once_with("kar")
    repo.list_all.return_value = [Patient(name="X Y", dob=date(2000, 1, 1), phone="0")]
    assert len(service.search("")) == 1
    assert service.list_all() == repo.list_all.return_value


def test_normalise_phone():
    assert normalise_phone("(017) 11-000 001") == "01711000001"
    assert normalise_phone(None) == ""


def test_channels_can_be_injected(repo):
    service = PatientService(repo, channels=["sms", "whatsapp"])
    p = service.register("Karim Uddin", "1990-05-01", "01711000001",
                         preferred_channel="whatsapp")
    assert p.preferred_channel == "whatsapp"
