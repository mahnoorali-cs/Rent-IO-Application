"""Push notifications to phones.

A sender has one method: send(tokens, title, body, data) -> list of tokens that are no longer valid.
  LogSender      development: writes the push to the runserver terminal
  NullSender     sends nothing (tests, or until push is set up)
  FCM (later)    Firebase Cloud Messaging via the firebase-admin package; needs the Firebase project key
Choose with PUSH["SENDER"] in settings (or PUSH_SENDER in .env).
"""
from __future__ import annotations

import logging

from django.conf import settings
from django.db import transaction
from django.utils.module_loading import import_string

logger = logging.getLogger(__name__)

# Which Profile → NOTIFICATIONS toggle controls each type's push. Types not listed always push.
TOGGLE_FOR_TYPE = {
    "new_match": "new_matches",
    "new_message": "messages",
    "visit_request": "visits", "visit_scheduled": "visits", "visit_declined": "visits", "visit_cancelled": "visits",
    "tenancy_started": "rent_reminders", "cash_payment_to_confirm": "rent_reminders",
    "payment_confirmed": "rent_reminders", "payment_rejected": "rent_reminders", "rent_reminder": "rent_reminders",
}


class NullSender:
    def send(self, tokens: list[str], title: str, body: str, data: dict) -> list[str]:
        return []


class LogSender:
    def send(self, tokens: list[str], title: str, body: str, data: dict) -> list[str]:
        logger.warning("PUSH to %d device(s): %s | %s | %s", len(tokens), title, body, data)
        return []


def _sender():
    return import_string(settings.PUSH["SENDER"])()


def _allowed(notification) -> bool:
    from accounts.models import NotificationSettings

    toggle = TOGGLE_FOR_TYPE.get(notification.type)
    if toggle is None:
        return True
    prefs = NotificationSettings.objects.filter(user_id=notification.user_id).values_list(toggle, flat=True).first()
    return prefs is not False  # no settings row yet = on


def push_after_commit(notification) -> None:
    """Called by notify(); sends once the database change is final. Never raises into the request."""
    def send():
        from accounts.models import UserDevice

        try:
            if not _allowed(notification):
                return
            tokens = list(UserDevice.objects.filter(user_id=notification.user_id).values_list("push_token", flat=True))
            if not tokens:
                return
            data = {"notification_id": str(notification.pk), "type": notification.type}
            dead = _sender().send(tokens, notification.title, notification.body, data)
            if dead:
                UserDevice.objects.filter(push_token__in=dead).delete()  # uninstalled apps
        except Exception:  # push must never break the API call that caused it
            logger.exception("Push failed for notification %s", notification.pk)

    transaction.on_commit(send)
