from datetime import date, datetime

from django.urls import reverse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from listings.serializers import listing_title

from . import services
from .models import (InstallmentStatus, RentInstallment, RentPayment, RentPaymentMethod, RentPaymentStatus, Tenancy,
                     VisitRequest, VisitSlot)


@extend_schema_field({"type": "string", "pattern": r"^\d{4}-\d{2}$", "example": "2026-12"})
class MonthField(serializers.Field):
    """'2026-12' in and out; stored as the 1st of the month."""

    default_error_messages = {"invalid": "Use the format YYYY-MM, e.g. 2026-12."}

    def to_internal_value(self, value):
        try:
            return datetime.strptime(str(value), "%Y-%m").date()
        except ValueError:
            self.fail("invalid")

    def to_representation(self, value: date):
        return value.strftime("%Y-%m") if value else None


def person(user) -> dict | None:
    return {"public_id": user.public_id, "full_name": user.full_name} if user else None


def property_summary(prop) -> dict:
    return {"public_id": prop.public_id, "title": listing_title(prop),
            "area": prop.area.name if prop.area_id else None}


# ================================================================ visits

class VisitCreateSerializer(serializers.Serializer):
    preferred_date = serializers.DateField()
    preferred_slot = serializers.ChoiceField(choices=VisitSlot.choices)
    note = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class VisitScheduleSerializer(serializers.Serializer):
    scheduled_at = serializers.DateTimeField(help_text="e.g. 2026-12-13T16:00:00+05:00")


class VisitSerializer(serializers.ModelSerializer):
    requester = serializers.SerializerMethodField()
    property = serializers.SerializerMethodField()

    class Meta:
        model = VisitRequest
        fields = ["id", "property", "requester", "preferred_date", "preferred_slot", "note", "status",
                  "scheduled_at", "created_at"]

    def get_requester(self, visit) -> dict:
        return person(visit.requester)

    def get_property(self, visit) -> dict:
        return property_summary(visit.property)


class CandidateSerializer(serializers.Serializer):
    visit_request_id = serializers.IntegerField(source="id")
    user = serializers.SerializerMethodField()
    visit_status = serializers.CharField(source="status")
    scheduled_at = serializers.DateTimeField()

    def get_user(self, visit) -> dict:
        return person(visit.requester)


# ================================================================ tenancies

class TenancyCreateSerializer(serializers.Serializer):
    visit_request_id = serializers.IntegerField(help_text="From tenant-candidates")
    monthly_rent = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=1, required=False,
                                            help_text="Defaults to the listing's rent")
    due_day = serializers.IntegerField(min_value=1, max_value=28)
    start_month = MonthField(help_text="YYYY-MM")
    months = serializers.IntegerField(min_value=1, max_value=36, default=12)

    def validate_start_month(self, value):
        earliest = services.add_months(services.today().replace(day=1), -12)
        if value < earliest:
            raise serializers.ValidationError("Can't start more than 12 months ago.")
        return value


class TenancyEndSerializer(serializers.Serializer):
    end_month = MonthField(help_text="Last month of the tenancy, YYYY-MM")


class TenancyListSerializer(serializers.ModelSerializer):
    property = serializers.SerializerMethodField()
    landlord = serializers.SerializerMethodField()
    tenant = serializers.SerializerMethodField()
    start_month = MonthField()
    end_month = MonthField()

    class Meta:
        model = Tenancy
        fields = ["id", "status", "property", "landlord", "tenant", "monthly_rent", "due_day", "start_month",
                  "end_month"]

    def get_property(self, t) -> dict:
        return property_summary(t.property)

    def get_landlord(self, t) -> dict:
        return person(t.landlord)

    def get_tenant(self, t) -> dict:
        return person(t.tenant)


class TenancyDetailSerializer(TenancyListSerializer):
    """Rent record screen, for either role. Needs installments and payments prefetched."""

    my_role = serializers.SerializerMethodField()
    other_party = serializers.SerializerMethodField()
    paid_count = serializers.SerializerMethodField()
    total_months = serializers.SerializerMethodField()
    months = serializers.SerializerMethodField()
    current = serializers.SerializerMethodField()
    history = serializers.SerializerMethodField()

    class Meta(TenancyListSerializer.Meta):
        fields = ["id", "my_role", "status", "property", "other_party", "monthly_rent", "due_day", "start_month",
                  "end_month", "paid_count", "total_months", "months", "current", "history"]

    # helpers
    def _role(self, t) -> str:
        return "landlord" if self.context["request"].user.pk == t.landlord_id else "tenant"

    def _installments(self, t) -> list[RentInstallment]:
        return sorted(t.installments.all(), key=lambda i: i.period_month)

    def _receipt_url(self, payment) -> str | None:
        if not payment.receipt:
            return None
        return self.context["request"].build_absolute_uri(reverse("rent-payment-receipt", args=[payment.pk]))

    # fields
    def get_my_role(self, t) -> str:
        return self._role(t)

    def get_other_party(self, t) -> dict:
        role = self._role(t)
        other = t.tenant if role == "landlord" else t.landlord
        return {**person(other), "role": "tenant" if role == "landlord" else "landlord"}

    def get_paid_count(self, t) -> int:
        return sum(i.status == InstallmentStatus.PAID for i in t.installments.all())

    def get_total_months(self, t) -> int:
        return len(t.installments.all())

    def get_months(self, t) -> list[dict]:
        return [{"installment_id": i.pk, "month": i.period_month.strftime("%Y-%m"), "due_date": i.due_date,
                 "amount_due": i.amount_due, "status": services.effective_status(i)} for i in self._installments(t)]

    def get_current(self, t) -> dict | None:
        inst = next((i for i in self._installments(t) if i.status != InstallmentStatus.PAID), None)
        if inst is None:
            return None
        status = services.effective_status(inst)
        pending = next((p for p in inst.payments.all() if p.status == RentPaymentStatus.PENDING), None)
        role, active = self._role(t), t.status == "active"
        actions = []
        if active and role == "landlord":
            actions = {"due": ["send_reminder"], "awaiting_confirmation": ["confirm_received", "not_received"]}.get(status, [])
        elif active and status in ("due", "upcoming"):
            actions = ["submit_payment"]
        return {
            "installment_id": inst.pk, "month": inst.period_month.strftime("%Y-%m"), "due_date": inst.due_date,
            "amount_due": inst.amount_due, "status": status,
            "is_overdue": status == "due" and inst.due_date < services.today(),
            "pending_payment": {"id": pending.pk, "method": pending.method, "amount": pending.amount,
                                "paid_on": pending.paid_on, "receipt_url": self._receipt_url(pending)} if pending else None,
            "actions": actions,
        }

    def get_history(self, t) -> list[dict]:
        role = self._role(t)
        rows = []
        for inst in reversed(self._installments(t)):
            for p in sorted(inst.payments.all(), key=lambda p: p.created_at, reverse=True):
                if p.status == RentPaymentStatus.PENDING:
                    continue
                by = None
                if p.method == RentPaymentMethod.CASH:
                    by = "you" if role == "landlord" else "landlord"
                rows.append({"id": p.pk, "month": inst.period_month.strftime("%Y-%m"), "method": p.method,
                             "status": "paid" if p.status == RentPaymentStatus.CONFIRMED else "not_received",
                             "paid_on": p.paid_on, "confirmed_by": by, "receipt_url": self._receipt_url(p)})
        return rows


# ================================================================ rent payments

class RentPaymentCreateSerializer(serializers.Serializer):
    method = serializers.ChoiceField(choices=RentPaymentMethod.choices)
    paid_on = serializers.DateField()
    receipt = serializers.FileField(required=False, allow_null=True,
                                    help_text="Required for online: photo (JPEG/PNG/WebP) or PDF, up to 10 MB")


class RentPaymentSerializer(serializers.ModelSerializer):
    month = serializers.SerializerMethodField()
    installment_status = serializers.CharField(source="installment.status")

    class Meta:
        model = RentPayment
        fields = ["id", "month", "method", "amount", "paid_on", "status", "installment_status", "created_at"]

    def get_month(self, p) -> str:
        return p.installment.period_month.strftime("%Y-%m")
