"""Submit a listing (free or PKR 500), buy a boost, and apply gateway results.

Money rules:
* the amount is copied from the plan when the payment is created and checked again on the callback
* a callback is applied once: repeats and late duplicates change nothing (idempotent)
* the payment row is locked while it is applied, so two callbacks can't both fulfil it
"""
from __future__ import annotations

from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import exceptions

from accounts.models import User
from common.exceptions import Conflict
from listings.models import MediaType, Property, PropertyStatus

from .gateways import GatewayResult, gateway_for
from .models import Payment, PaymentStatus, PlanKind, PricingPlan, PropertyBoost

SUBMITTABLE = {PropertyStatus.DRAFT, PropertyStatus.PENDING_PAYMENT, PropertyStatus.REJECTED}
REQUIRED_TO_SUBMIT = ("area", "size_value", "size_unit", "monthly_rent")


# ---------------------------------------------------------------- listing fee

def listing_fee_plan() -> PricingPlan:
    return PricingPlan.objects.get(code="listing_fee", is_active=True)


def free_listing_available(user) -> bool:
    return not Property.objects.filter(owner=user, is_free_listing=True).exists()


def missing_for_submit(prop: Property) -> list[str]:
    missing = [f.replace("area", "area_id") for f in REQUIRED_TO_SUBMIT if getattr(prop, f) is None]
    if not prop.media.filter(media_type=MediaType.PHOTO).exists():
        missing.append("photos")
    return missing


def _fee_already_paid(prop: Property) -> bool:
    return prop.is_free_listing or prop.payments.filter(plan_kind=PlanKind.LISTING_FEE,
                                                         status=PaymentStatus.SUCCEEDED).exists()


def _to_review(prop: Property) -> None:
    prop.status, prop.submitted_at = PropertyStatus.PENDING_REVIEW, timezone.now()
    if prop.rejection_reason is not None:
        prop.rejection_reason = None


def submit_listing(prop: Property, *, method: str | None, request) -> Payment | None:
    """Returns None when no payment is needed (free listing, or the fee was paid before)."""
    if prop.status not in SUBMITTABLE:
        raise Conflict("This listing is already submitted.", code="already_submitted")
    if missing := missing_for_submit(prop):
        raise exceptions.ValidationError({field: ["Required before submitting."] for field in missing})

    with transaction.atomic():
        User.objects.select_for_update().get(pk=prop.owner_id)  # one submit at a time per owner (free listing)
        prop = Property.objects.select_for_update().get(pk=prop.pk)
        if not _fee_already_paid(prop) and free_listing_available(prop.owner):
            prop.is_free_listing = True
        if _fee_already_paid(prop):
            _to_review(prop)
            prop.save(update_fields=["status", "submitted_at", "rejection_reason", "is_free_listing", "updated_at"])
            return None
        if not method:
            raise exceptions.ValidationError({"payment_method": ["Choose how to pay the listing fee."]})
        payment = _new_payment(prop, listing_fee_plan(), method)
        prop.status = PropertyStatus.PENDING_PAYMENT
        prop.save(update_fields=["status", "updated_at"])
    _attach_checkout(payment, request)
    return payment


# ---------------------------------------------------------------- boosts

def buy_boost(prop: Property, *, plan_code: str, method: str, request) -> Payment:
    if prop.status != PropertyStatus.APPROVED:
        raise Conflict("Only live listings can be boosted.", code="not_live")
    plan = PricingPlan.objects.filter(code=plan_code, kind=PlanKind.BOOST, is_active=True).first()
    if plan is None:
        raise exceptions.ValidationError({"plan_code": ["Choose a boost package."]})
    with transaction.atomic():
        payment = _new_payment(prop, plan, method)
    _attach_checkout(payment, request)
    return payment


# ---------------------------------------------------------------- payments

def _new_payment(prop: Property, plan: PricingPlan, method: str) -> Payment:
    # Earlier unfinished attempts for the same thing are closed, so only the newest can be paid.
    prop.payments.filter(plan_kind=plan.kind, status=PaymentStatus.INITIATED).update(
        status=PaymentStatus.FAILED, updated_at=timezone.now())
    return Payment.objects.create(user_id=prop.owner_id, property=prop, pricing_plan=plan, plan_kind=plan.kind,
                                  amount=plan.price, method=method)


def _attach_checkout(payment: Payment, request) -> None:
    payment.checkout = gateway_for(payment.method).checkout(payment, request)


def apply_gateway_result(result: GatewayResult) -> Payment:
    with transaction.atomic():
        payment = (Payment.objects.select_for_update().select_related("pricing_plan")
                   .filter(public_id=result.payment_public_id).first())
        if payment is None:
            raise exceptions.NotFound("Unknown payment.")
        if payment.status in (PaymentStatus.SUCCEEDED, PaymentStatus.REFUNDED):
            return payment  # already applied: callbacks can repeat
        if result.amount != payment.amount:
            raise exceptions.ValidationError("Amount does not match the payment.", code="amount_mismatch")

        payment.gateway_reference = result.reference
        payment.gateway_response = result.raw
        if not result.succeeded:
            payment.status = PaymentStatus.FAILED
            payment.save(update_fields=["status", "gateway_reference", "gateway_response", "updated_at"])
            return payment

        payment.status, payment.paid_at = PaymentStatus.SUCCEEDED, timezone.now()
        try:
            with transaction.atomic():
                payment.save(update_fields=["status", "paid_at", "gateway_reference", "gateway_response", "updated_at"])
        except IntegrityError:
            raise Conflict("This listing fee was already paid.", code="already_paid")
        _fulfil(payment)
    return payment


def _fulfil(payment: Payment) -> None:
    prop = Property.objects.select_for_update().get(pk=payment.property_id)
    if payment.plan_kind == PlanKind.LISTING_FEE:
        if prop.status == PropertyStatus.PENDING_PAYMENT:
            _to_review(prop)
            prop.save(update_fields=["status", "submitted_at", "rejection_reason", "updated_at"])
    else:
        now = timezone.now()
        starts = max(now, prop.boosted_until or now)  # a new boost starts when the current one ends
        PropertyBoost.objects.create(property=prop, payment=payment, starts_at=starts,
                                     ends_at=starts + timedelta(days=payment.pricing_plan.duration_days))
