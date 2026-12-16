"""Create in-app notifications (and push them). Call inside the same transaction as the change it reports,
so a notification never exists for something that was rolled back.
"""
from django.utils import timezone

from .models import Notification
from .push import push_after_commit


def notify(user, type: str, title: str, body: str = "", *, actor=None, property=None, visit_request=None,
           rent_installment=None, conversation=None) -> Notification:
    note = Notification.objects.create(
        user=user, actor=actor, type=type, title=title[:120], body=body[:255], property=property,
        visit_request=visit_request, rent_installment=rent_installment, conversation=conversation,
    )
    push_after_commit(note)
    return note


def notify_message(user, *, conversation, actor, title: str, body: str) -> Notification:
    """Chat: keep one unread notification per conversation, updated with the latest message (no spam)."""
    note = (Notification.objects.select_for_update()
            .filter(user=user, type="new_message", conversation=conversation, read_at__isnull=True).first())
    if note is None:
        return notify(user, "new_message", title, body, actor=actor, property=conversation.property,
                      conversation=conversation)
    note.title, note.body, note.actor, note.created_at = title[:120], body[:255], actor, timezone.now()
    note.save(update_fields=["title", "body", "actor", "created_at"])
    push_after_commit(note)
    return note
