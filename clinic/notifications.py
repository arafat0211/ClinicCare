"""M5 Notifications - FACTORY METHOD pattern (creational).

``NotificationCreator.notify_patient`` holds the shared sending logic and calls
the factory method ``create_notification``. Each subclass decides which
concrete ``Notification`` to build, so the caller never names a concrete
channel class.

Adding a channel (e.g. WhatsApp) = one new ``Notification`` subclass plus one
new creator decorated with ``@register_channel("whatsapp")``. No existing class
is edited (NFR5). Sending is simulated: messages are logged and saved in the
outbox table.
"""
from __future__ import annotations

import logging
import re
from abc import ABC, abstractmethod
from typing import Callable, Dict, List, Optional, Type

from .models import Message, ValidationError
from .repositories import MessageRepository

log = logging.getLogger(__name__)

SMS_MAX_LENGTH = 160
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_RE = re.compile(r"^\+?\d{7,15}$")


# --------------------------------------------------------------------------- products
class Notification(ABC):
    """Product interface: something that can deliver a message."""

    channel = ""

    def __init__(self, outbox: Optional[MessageRepository] = None) -> None:
        self.outbox = outbox

    @abstractmethod
    def send(self, to: str, body: str) -> Message:
        """Deliver ``body`` to ``to`` and return the sent message."""

    def _record(self, to: str, body: str) -> Message:
        message = Message(channel=self.channel, recipient=to, body=body)
        log.info("[%s] to %s: %s", self.channel.upper(), to, body)
        if self.outbox is not None:
            self.outbox.add(message)
        return message


class EmailNotification(Notification):
    channel = "email"

    def send(self, to: str, body: str) -> Message:
        if not _EMAIL_RE.match(to or ""):
            raise ValidationError(f"Invalid email address: {to!r}")
        return self._record(to, body)


class SmsNotification(Notification):
    channel = "sms"

    def send(self, to: str, body: str) -> Message:
        if not _PHONE_RE.match(to or ""):
            raise ValidationError(f"Invalid phone number: {to!r}")
        if len(body) > SMS_MAX_LENGTH:
            body = body[: SMS_MAX_LENGTH - 3] + "..."
        return self._record(to, body)


# --------------------------------------------------------------------------- creators
class NotificationCreator(ABC):
    """Creator: shared workflow + abstract factory method."""

    def __init__(self, outbox: Optional[MessageRepository] = None) -> None:
        self.outbox = outbox

    @abstractmethod
    def create_notification(self) -> Notification:
        """Factory method - subclasses choose the concrete Notification."""

    def notify_patient(self, to: str, body: str) -> Message:
        notification = self.create_notification()
        return notification.send(to, body)


_CHANNELS: Dict[str, Type[NotificationCreator]] = {}


def register_channel(name: str) -> Callable[[Type[NotificationCreator]], Type[NotificationCreator]]:
    """Class decorator: make a creator available under ``name``."""

    def decorator(cls: Type[NotificationCreator]) -> Type[NotificationCreator]:
        _CHANNELS[name] = cls
        return cls

    return decorator


@register_channel("email")
class EmailCreator(NotificationCreator):
    def create_notification(self) -> Notification:
        return EmailNotification(self.outbox)


@register_channel("sms")
class SmsCreator(NotificationCreator):
    def create_notification(self) -> Notification:
        return SmsNotification(self.outbox)


def available_channels() -> List[str]:
    return sorted(_CHANNELS)


def build_creators(outbox: Optional[MessageRepository] = None) -> Dict[str, NotificationCreator]:
    """One creator instance per registered channel."""
    return {name: cls(outbox) for name, cls in _CHANNELS.items()}
