"""Factory Method pattern: creators decide which Notification is built."""
from unittest.mock import create_autospec

import pytest

from clinic import notifications
from clinic.models import Message, ValidationError
from clinic.notifications import (
    SMS_MAX_LENGTH,
    EmailCreator,
    EmailNotification,
    Notification,
    NotificationCreator,
    SmsCreator,
    SmsNotification,
    available_channels,
    build_creators,
    register_channel,
)
from clinic.repositories import MessageRepository


@pytest.fixture
def outbox():
    return create_autospec(MessageRepository, instance=True)


@pytest.mark.parametrize("creator_cls,product_cls", [
    (EmailCreator, EmailNotification), (SmsCreator, SmsNotification),
])
def test_factory_method_returns_matching_product(creator_cls, product_cls):
    assert isinstance(creator_cls().create_notification(), product_cls)


def test_email_is_sent_and_stored_in_outbox(outbox):
    msg = EmailCreator(outbox).notify_patient("a@b.com", "Hello")
    assert isinstance(msg, Message)
    assert (msg.channel, msg.recipient, msg.body) == ("email", "a@b.com", "Hello")
    outbox.add.assert_called_once_with(msg)


def test_sms_is_truncated_to_160_chars(outbox):
    msg = SmsCreator(outbox).notify_patient("+8801711000000", "x" * 300)
    assert len(msg.body) == SMS_MAX_LENGTH
    assert msg.body.endswith("...")


@pytest.mark.parametrize("creator,to", [(EmailCreator, "not-an-email"), (SmsCreator, "12ab")])
def test_bad_address_is_rejected_and_nothing_stored(outbox, creator, to):
    with pytest.raises(ValidationError):
        creator(outbox).notify_patient(to, "Hi")
    outbox.add.assert_not_called()


def test_works_without_outbox():
    assert SmsCreator().notify_patient("01711000000", "Hi").channel == "sms"


def test_build_creators_has_one_per_channel(outbox):
    creators = build_creators(outbox)
    assert set(creators) == set(available_channels()) >= {"email", "sms"}
    assert all(c.outbox is outbox for c in creators.values())


@pytest.fixture
def whatsapp_channel():
    """NFR5 demo: a new channel is one product + one creator; nothing else changes."""

    class WhatsAppNotification(Notification):
        channel = "whatsapp"

        def send(self, to, body):
            return self._record(to, body)

    @register_channel("whatsapp")
    class WhatsAppCreator(NotificationCreator):
        def create_notification(self):
            return WhatsAppNotification(self.outbox)

    yield WhatsAppCreator
    notifications._CHANNELS.pop("whatsapp", None)


def test_new_channel_plugs_in(whatsapp_channel, outbox):
    assert "whatsapp" in available_channels()
    msg = build_creators(outbox)["whatsapp"].notify_patient("01711000000", "Hi")
    assert msg.channel == "whatsapp"
