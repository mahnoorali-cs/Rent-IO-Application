from django.conf import settings
from django.db import models
from django.db.models import F, Q

from common.models import TimeStampedModel, in_choices

from .storage import get_private_storage


# ================================================================ visits

class VisitSlot(models.TextChoices):
    MORNING = "morning", "Morning"
    AFTERNOON = "afternoon", "Afternoon"
    EVENING = "evening", "Evening"


class VisitStatus(models.TextChoices):
    REQUESTED = "requested", "New request"
    SCHEDULED = "scheduled", "Visit set"
    DECLINED = "declined", "Declined"
    CANCELLED = "cancelled", "Cancelled"
    COMPLETED = "completed", "Completed"


class VisitRequest(TimeStampedModel):
    """Screens: Request visit (tenant), Visit requests (landlord)."""

    property = models.ForeignKey("listings.Property", on_delete=models.CASCADE, related_name="visit_requests")
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="visit_requests")
    preferred_date = models.DateField()
    preferred_slot = models.CharField(max_length=9, choices=VisitSlot.choices)
    note = models.CharField(max_length=255, blank=True, default="")
    status = models.CharField(max_length=9, choices=VisitStatus.choices, default=VisitStatus.REQUESTED)
    scheduled_at = models.DateTimeField(null=True, blank=True)
    responded_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="+")
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "visit_requests"
        indexes = [
            models.Index(fields=["property", "status"], name="visit_requests_property_idx"),
            models.Index(fields=["requester", "-created_at"], name="visit_requests_requester_idx"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["id", "property", "requester"], name="visit_requests_triple_uniq"),
            models.UniqueConstraint(fields=["property", "requester"], condition=Q(status__in=["requested", "scheduled"]),
                                    name="visit_requests_one_open"),
            in_choices("preferred_slot", VisitSlot, "visit_requests_slot_chk"),
            in_choices("status", VisitStatus, "visit_requests_status_chk"),
            models.CheckConstraint(condition=~Q(status__in=["scheduled", "completed"]) | Q(scheduled_at__isnull=False),
                                   name="visit_requests_scheduled_chk"),
            models.CheckConstraint(condition=Q(status__in=["requested", "cancelled"]) | Q(responded_at__isnull=False),
                                   name="visit_requests_responded_chk"),
            models.CheckConstraint(
                condition=Q(status="cancelled", cancelled_at__isnull=False)
                | (~Q(status="cancelled") & Q(cancelled_at__isnull=True)),
                name="visit_requests_cancelled_chk"),
        ]


# ================================================================ tenancies

class TenancyStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    ENDED = "ended", "Ended"
    CANCELLED = "cancelled", "Cancelled"


class Tenancy(TimeStampedModel):
    """Created by "Mark as rented". The no-overlap rule and the landlord = owner rule are added
    in the 0002_database_rules migration (Django has no field type for them)."""

    property = models.ForeignKey("listings.Property", on_delete=models.RESTRICT, related_name="tenancies")
    landlord = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.RESTRICT, related_name="tenancies_as_landlord")
    tenant = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.RESTRICT, related_name="tenancies_as_tenant")
    visit_request = models.ForeignKey(VisitRequest, null=True, blank=True, on_delete=models.RESTRICT, related_name="+")
    monthly_rent = models.DecimalField(max_digits=12, decimal_places=2)
    due_day = models.PositiveSmallIntegerField(help_text="1-28")
    start_month = models.DateField(help_text="Always the 1st of the month")
    end_month = models.DateField(null=True, blank=True, help_text="Last month covered (1st of the month)")
    status = models.CharField(max_length=9, choices=TenancyStatus.choices, default=TenancyStatus.ACTIVE)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "tenancies"
        verbose_name_plural = "tenancies"
        indexes = [
            models.Index(fields=["property", "landlord"], name="tenancies_property_idx"),
            models.Index(fields=["landlord", "status"], name="tenancies_landlord_idx"),
            models.Index(fields=["tenant", "status"], name="tenancies_tenant_idx"),
            models.Index(fields=["visit_request", "property", "tenant"], name="tenancies_visit_idx"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["id", "tenant"], name="tenancies_id_tenant_uniq"),
            models.UniqueConstraint(fields=["id", "landlord"], name="tenancies_id_landlord_uniq"),
            models.UniqueConstraint(fields=["property"], condition=Q(status="active"), name="tenancies_one_active"),
            in_choices("status", TenancyStatus, "tenancies_status_chk"),
            models.CheckConstraint(condition=~Q(landlord=F("tenant")), name="tenancies_parties_chk"),
            models.CheckConstraint(condition=Q(monthly_rent__gt=0), name="tenancies_rent_chk"),
            models.CheckConstraint(condition=Q(due_day__gte=1, due_day__lte=28), name="tenancies_due_day_chk"),
            models.CheckConstraint(condition=Q(start_month__day=1), name="tenancies_start_month_chk"),
            models.CheckConstraint(condition=Q(end_month__day=1) | Q(end_month__isnull=True), name="tenancies_end_month_chk"),
            models.CheckConstraint(condition=Q(end_month__gte=F("start_month")) | Q(end_month__isnull=True),
                                   name="tenancies_period_chk"),
            models.CheckConstraint(
                condition=Q(status="active", ended_at__isnull=True) | (~Q(status="active") & Q(ended_at__isnull=False)),
                name="tenancies_ended_chk"),
        ]


# ================================================================ rent record

class InstallmentStatus(models.TextChoices):
    UPCOMING = "upcoming", "Upcoming"
    DUE = "due", "Due"
    AWAITING_CONFIRMATION = "awaiting_confirmation", "Awaiting confirmation"
    PAID = "paid", "Paid"


class RentInstallment(TimeStampedModel):
    """One row per month (the 12 tiles). Awaiting / Paid follow rent_payments through a database trigger."""

    tenancy = models.ForeignKey(Tenancy, on_delete=models.RESTRICT, related_name="installments")
    period_month = models.DateField(help_text="Always the 1st of the month")
    due_date = models.DateField()
    amount_due = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=21, choices=InstallmentStatus.choices, default=InstallmentStatus.UPCOMING)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "rent_installments"
        ordering = ["period_month"]
        indexes = [models.Index(fields=["due_date"], name="rent_installments_open_idx",
                                condition=Q(status__in=["upcoming", "due"]))]
        constraints = [
            models.UniqueConstraint(fields=["tenancy", "period_month"], name="rent_installments_period_uniq"),
            models.UniqueConstraint(fields=["id", "tenancy"], name="rent_installments_id_tenancy_uniq"),
            in_choices("status", InstallmentStatus, "rent_installments_status_chk"),
            models.CheckConstraint(condition=Q(amount_due__gt=0), name="rent_installments_amount_chk"),
            models.CheckConstraint(condition=Q(period_month__day=1), name="rent_installments_period_chk"),
            models.CheckConstraint(
                condition=Q(due_date__gte=F("period_month"), due_date__year=F("period_month__year"),
                            due_date__month=F("period_month__month")),
                name="rent_installments_due_in_month_chk"),
            models.CheckConstraint(
                condition=Q(status="paid", paid_at__isnull=False) | (~Q(status="paid") & Q(paid_at__isnull=True)),
                name="rent_installments_paid_chk"),
        ]


class RentPaymentMethod(models.TextChoices):
    ONLINE = "online", "Online"
    CASH = "cash", "Cash"


class RentPaymentStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    CONFIRMED = "confirmed", "Confirmed"
    REJECTED = "rejected", "Not received"


class RentPayment(models.Model):
    """Tenant's "Submit payment". Online + receipt is confirmed at once; cash waits for the landlord."""

    tenancy = models.ForeignKey(Tenancy, on_delete=models.RESTRICT, related_name="payments")
    installment = models.ForeignKey(RentInstallment, on_delete=models.RESTRICT, related_name="payments")
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.RESTRICT, related_name="+",
                                     help_text="Must be the tenant (composite FK in the database)")
    method = models.CharField(max_length=6, choices=RentPaymentMethod.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    paid_on = models.DateField()
    receipt = models.FileField(upload_to="receipts/", storage=get_private_storage, max_length=255, null=True,
                               blank=True, db_column="receipt_key", help_text="Private: never served at a public URL")
    status = models.CharField(max_length=9, choices=RentPaymentStatus.choices, default=RentPaymentStatus.PENDING)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.RESTRICT,
                                    related_name="+", help_text="Must be the landlord (composite FK in the database)")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "rent_payments"
        indexes = [
            models.Index(fields=["installment", "tenancy"], name="rent_payments_installment_idx"),
            models.Index(fields=["tenancy", "submitted_by"], name="rent_payments_tenancy_idx"),
            models.Index(fields=["tenancy", "reviewed_by"], name="rent_payments_reviewer_idx"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["installment"], condition=Q(status="pending"), name="rent_payments_one_pending"),
            models.UniqueConstraint(fields=["installment"], condition=Q(status="confirmed"),
                                    name="rent_payments_one_confirmed"),
            in_choices("method", RentPaymentMethod, "rent_payments_method_chk"),
            in_choices("status", RentPaymentStatus, "rent_payments_status_chk"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="rent_payments_amount_chk"),
            models.CheckConstraint(condition=Q(method="cash") | (Q(receipt__isnull=False) & ~Q(receipt="")),
                                   name="rent_payments_receipt_chk"),
            models.CheckConstraint(condition=Q(method="cash") | Q(status="confirmed"), name="rent_payments_online_chk"),
            models.CheckConstraint(
                condition=Q(method="online") | Q(status="pending", reviewed_at__isnull=True)
                | (~Q(status="pending") & Q(reviewed_at__isnull=False)),
                name="rent_payments_reviewed_chk"),
            models.CheckConstraint(
                condition=Q(reviewed_by__isnull=True, reviewed_at__isnull=True)
                | Q(reviewed_by__isnull=False, reviewed_at__isnull=False),
                name="rent_payments_reviewer_chk"),
        ]
