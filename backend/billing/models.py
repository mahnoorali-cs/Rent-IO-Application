import uuid

from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeOperators
from django.db import models
from django.db.models import F, Func, Q

from common.models import TimeStampedModel, in_choices


class PlanKind(models.TextChoices):
    LISTING_FEE = "listing_fee", "Listing fee"
    BOOST = "boost", "Boost"


class PricingPlan(models.Model):
    """Listing fee (PKR 500) and boost packages (7 / 15 / 30 days). Payments keep their own amount."""

    kind = models.CharField(max_length=11, choices=PlanKind.choices)
    code = models.SlugField(max_length=30, unique=True)
    name = models.CharField(max_length=60)
    price = models.DecimalField(max_digits=12, decimal_places=2)
    duration_days = models.PositiveSmallIntegerField(null=True, blank=True)
    shown_in_suggestions = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "pricing_plans"
        constraints = [
            in_choices("kind", PlanKind, "pricing_plans_kind_chk"),
            models.UniqueConstraint(fields=["id", "kind"], name="pricing_plans_id_kind_uniq"),
            models.CheckConstraint(condition=Q(price__gte=0), name="pricing_plans_price_chk"),
            models.CheckConstraint(
                condition=Q(kind="boost", duration_days__isnull=False, duration_days__gte=1, duration_days__lte=365)
                | Q(kind="listing_fee", duration_days__isnull=True),
                name="pricing_plans_duration_chk"),
        ]

    def __str__(self):
        return f"{self.name} (PKR {self.price})"


class PaymentMethod(models.TextChoices):
    JAZZCASH = "jazzcash", "JazzCash"
    EASYPAISA = "easypaisa", "Easypaisa"
    CARD = "card", "Debit / credit card"


class PaymentStatus(models.TextChoices):
    INITIATED = "initiated", "Initiated"
    PENDING = "pending", "Pending"
    SUCCEEDED = "succeeded", "Succeeded"
    FAILED = "failed", "Failed"
    REFUNDED = "refunded", "Refunded"


class Payment(TimeStampedModel):
    """Gateway payments for listing fees and boosts. Rent never goes through here."""

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.RESTRICT, related_name="payments",
                             help_text="Must own the property (composite FK in the database)")
    property = models.ForeignKey("listings.Property", on_delete=models.RESTRICT, related_name="payments")
    pricing_plan = models.ForeignKey(PricingPlan, on_delete=models.RESTRICT, related_name="payments")
    plan_kind = models.CharField(max_length=11, choices=PlanKind.choices,
                                 help_text="Copied from the plan and locked to it by a composite FK")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default="PKR")
    method = models.CharField(max_length=9, choices=PaymentMethod.choices)
    status = models.CharField(max_length=9, choices=PaymentStatus.choices, default=PaymentStatus.INITIATED)
    gateway_reference = models.CharField(max_length=100, unique=True, null=True, blank=True)
    gateway_response = models.JSONField(null=True, blank=True, help_text="Never store card numbers or wallet PINs")
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "payments"
        indexes = [
            models.Index(fields=["user", "-created_at"], name="payments_user_idx"),
            models.Index(fields=["property", "user"], name="payments_property_idx"),
            models.Index(fields=["pricing_plan", "plan_kind"], name="payments_plan_idx"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["id", "property", "plan_kind"], name="payments_id_property_kind_uniq"),
            models.UniqueConstraint(fields=["property"], condition=Q(plan_kind="listing_fee", status="succeeded"),
                                    name="payments_one_listing_fee"),
            in_choices("plan_kind", PlanKind, "payments_plan_kind_chk"),
            in_choices("method", PaymentMethod, "payments_method_chk"),
            in_choices("status", PaymentStatus, "payments_status_chk"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="payments_amount_chk"),
            models.CheckConstraint(condition=Q(currency="PKR"), name="payments_currency_chk"),
            models.CheckConstraint(
                condition=Q(status__in=["succeeded", "refunded"], paid_at__isnull=False)
                | (~Q(status__in=["succeeded", "refunded"]) & Q(paid_at__isnull=True)),
                name="payments_paid_chk"),
        ]


class TsTzRange(Func):
    function = "TSTZRANGE"
    output_field = DateTimeRangeField()


class PropertyBoost(models.Model):
    """A paid boost period. Periods never overlap for one listing."""

    property = models.ForeignKey("listings.Property", on_delete=models.CASCADE, related_name="boosts")
    payment = models.OneToOneField(Payment, on_delete=models.RESTRICT, related_name="boost")
    payment_kind = models.CharField(max_length=11, default="boost", editable=False)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "property_boosts"
        indexes = [models.Index(fields=["property", "-ends_at"], name="property_boosts_property_idx")]
        constraints = [
            models.CheckConstraint(condition=Q(payment_kind="boost"), name="property_boosts_payment_kind_chk"),
            models.CheckConstraint(condition=Q(ends_at__gt=F("starts_at")), name="property_boosts_dates_chk"),
            ExclusionConstraint(
                name="property_boosts_no_overlap",
                expressions=[("property", RangeOperators.EQUAL),
                             (TsTzRange("starts_at", "ends_at"), RangeOperators.OVERLAPS)],
            ),
        ]
