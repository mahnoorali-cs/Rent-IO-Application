"""Chat and notification actions."""
from __future__ import annotations

from datetime import datetime, timezone as dt_timezone

from django.db import IntegrityError, transaction
from django.db.models import (Case, CharField, Count, DateTimeField, Exists, F, IntegerField, OuterRef, Q, Subquery,
                              Value, When)
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework import exceptions

from listings.models import Property, PropertyStatus
from rentals.models import Tenancy

from .models import Conversation, Message, Notification
from .notify import notify_message

EPOCH = datetime(1970, 1, 1, tzinfo=dt_timezone.utc)


# ================================================================ queries

def conversations_for(user):
    """Chats list: other person, last message, unread count and role label, all in one query."""
    last = Message.objects.filter(conversation=OuterRef("pk")).order_by("-created_at", "-id")
    unread = (Message.objects.filter(conversation=OuterRef("pk"), created_at__gt=OuterRef("my_last_read"))
              .exclude(sender=user).order_by().values("conversation").annotate(n=Count("id")).values("n"))
    return (Conversation.objects.filter(Q(landlord=user) | Q(customer=user))
            .select_related("property__area", "landlord", "customer")
            .annotate(
                my_last_read=Coalesce(Case(When(landlord=user, then=F("landlord_last_read_at")),
                                           default=F("customer_last_read_at"), output_field=DateTimeField()),
                                      Value(EPOCH, output_field=DateTimeField())),
                last_body=Subquery(last.values("body")[:1], output_field=CharField()),
                last_sender_id=Subquery(last.values("sender_id")[:1]),
                last_created_at=Subquery(last.values("created_at")[:1]),
                customer_is_tenant=Exists(Tenancy.objects.filter(property=OuterRef("property"),
                                                                 tenant=OuterRef("customer"), status="active")),
            )
            .annotate(unread_count=Coalesce(Subquery(unread, output_field=IntegerField()), 0))
            .order_by(F("last_message_at").desc(nulls_last=True), "-created_at"))


# ================================================================ chat

def start_conversation(user, prop: Property) -> tuple[Conversation, bool]:
    """Get or create the chat between this user and the listing's owner."""
    if prop.owner_id == user.pk:
        raise exceptions.PermissionDenied("This is your own listing.")
    allowed = prop.status == PropertyStatus.APPROVED or (
        prop.status == PropertyStatus.RENTED and prop.tenancies.filter(tenant=user, status="active").exists())
    if not allowed:
        raise exceptions.NotFound()
    try:
        with transaction.atomic():
            return Conversation.objects.get_or_create(property=prop, customer=user,
                                                      defaults={"landlord_id": prop.owner_id})
    except IntegrityError:  # both tapped "Chat" at the same moment
        return Conversation.objects.get(property=prop, customer=user), False


def _read_field(conversation: Conversation, user) -> str:
    return "landlord_last_read_at" if user.pk == conversation.landlord_id else "customer_last_read_at"


def send_message(conversation: Conversation, sender, body: str) -> Message:
    body = body.strip()
    if not body:
        raise exceptions.ValidationError({"body": ["Write a message."]})
    with transaction.atomic():
        message = Message.objects.create(conversation=conversation, sender=sender, body=body)
        Conversation.objects.filter(pk=conversation.pk).update(**{_read_field(conversation, sender): message.created_at})
        recipient = conversation.customer if sender.pk == conversation.landlord_id else conversation.landlord
        notify_message(recipient, conversation=conversation, actor=sender, title=sender.full_name,
                       body=body if len(body) <= 100 else body[:97] + "...")
    return message


def mark_read(conversation: Conversation, user) -> None:
    now = timezone.now()
    with transaction.atomic():
        Conversation.objects.filter(pk=conversation.pk).update(**{_read_field(conversation, user): now})
        Notification.objects.filter(user=user, conversation=conversation, read_at__isnull=True).update(read_at=now)


# ================================================================ notifications

def mark_notification_read(user, pk: int) -> None:
    updated = Notification.objects.filter(user=user, pk=pk).update(read_at=Coalesce(F("read_at"), timezone.now()))
    if not updated:
        raise exceptions.NotFound()


def mark_all_read(user) -> int:
    return Notification.objects.filter(user=user, read_at__isnull=True).update(read_at=timezone.now())
