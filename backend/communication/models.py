from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Length
from django.db.models.lookups import LessThanOrEqual

from common.models import in_choices


# ================================================================ chat

class Conversation(models.Model):
    """One thread per listing per interested user. Landlord / Customer / Tenant labels are worked out, not stored."""

    property = models.ForeignKey("listings.Property", on_delete=models.CASCADE, related_name="conversations")
    landlord = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+",
                                 help_text="Must own the property (composite FK in the database)")
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    landlord_last_read_at = models.DateTimeField(null=True, blank=True)
    customer_last_read_at = models.DateTimeField(null=True, blank=True)
    last_message_at = models.DateTimeField(null=True, blank=True, editable=False,
                                           help_text="Kept in sync by a database trigger")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "conversations"
        indexes = [
            models.Index(F("landlord"), F("last_message_at").desc(nulls_last=True), name="conversations_landlord_idx"),
            models.Index(F("customer"), F("last_message_at").desc(nulls_last=True), name="conversations_customer_idx"),
            models.Index(fields=["property", "landlord"], name="conversations_property_idx"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["property", "customer"], name="conversations_property_customer_uniq"),
            models.CheckConstraint(condition=~Q(landlord=F("customer")), name="conversations_parties_chk"),
        ]


class Message(models.Model):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+",
                               help_text="Must be one of the two people in the conversation (database trigger)")
    body = models.TextField(max_length=4000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "messages"
        ordering = ["created_at"]
        indexes = [models.Index(fields=["conversation", "-created_at"], name="messages_conversation_idx")]
        constraints = [
            models.CheckConstraint(condition=~Q(body__regex=r"^\s*$") & LessThanOrEqual(Length("body"), 4000),
                                   name="messages_body_chk"),
        ]


# ================================================================ notifications

class NotificationType(models.TextChoices):
    NEW_MATCH = "new_match", "New match"
    LISTING_APPROVED = "listing_approved", "Listing approved"
    LISTING_REJECTED = "listing_rejected", "Listing rejected"
    BOOST_EXPIRING = "boost_expiring", "Boost expiring"
    VISIT_REQUEST = "visit_request", "Visit request"
    VISIT_SCHEDULED = "visit_scheduled", "Visit scheduled"
    VISIT_DECLINED = "visit_declined", "Visit declined"
    VISIT_CANCELLED = "visit_cancelled", "Visit cancelled"
    TENANCY_STARTED = "tenancy_started", "Tenancy started"
    CASH_PAYMENT_TO_CONFIRM = "cash_payment_to_confirm", "Confirm cash payment"
    PAYMENT_CONFIRMED = "payment_confirmed", "Payment confirmed"
    PAYMENT_REJECTED = "payment_rejected", "Payment not received"
    RENT_REMINDER = "rent_reminder", "Rent reminder"
    NEW_MESSAGE = "new_message", "New message"


PROPERTY_TYPES = ["new_match", "listing_approved", "listing_rejected", "boost_expiring", "tenancy_started"]
VISIT_TYPES = ["visit_request", "visit_scheduled", "visit_declined", "visit_cancelled"]
RENT_TYPES = ["cash_payment_to_confirm", "payment_confirmed", "payment_rejected", "rent_reminder"]


class Notification(models.Model):
    """In-app feed. Typed links (not JSON) so a deep link never points at a missing row."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                              help_text='Who caused it, e.g. the landlord who pressed "Send reminder"')
    type = models.CharField(max_length=23, choices=NotificationType.choices)
    title = models.CharField(max_length=120)
    body = models.CharField(max_length=255, blank=True, default="")
    property = models.ForeignKey("listings.Property", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    visit_request = models.ForeignKey("rentals.VisitRequest", null=True, blank=True, on_delete=models.CASCADE,
                                      related_name="+")
    rent_installment = models.ForeignKey("rentals.RentInstallment", null=True, blank=True, on_delete=models.CASCADE,
                                         related_name="+")
    conversation = models.ForeignKey(Conversation, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "notifications"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "-created_at"], name="notifications_user_idx"),
            models.Index(fields=["user"], name="notifications_unread_idx", condition=Q(read_at__isnull=True)),
            models.Index(fields=["rent_installment", "type", "-created_at"], name="notifications_installment_idx"),
        ]
        constraints = [
            in_choices("type", NotificationType, "notifications_type_chk"),
            models.CheckConstraint(condition=~Q(type__in=PROPERTY_TYPES) | Q(property__isnull=False),
                                   name="notifications_property_chk"),
            models.CheckConstraint(condition=~Q(type__in=VISIT_TYPES) | Q(visit_request__isnull=False),
                                   name="notifications_visit_chk"),
            models.CheckConstraint(condition=~Q(type__in=RENT_TYPES) | Q(rent_installment__isnull=False),
                                   name="notifications_rent_chk"),
            models.CheckConstraint(condition=~Q(type="new_message") | Q(conversation__isnull=False),
                                   name="notifications_message_chk"),
        ]
