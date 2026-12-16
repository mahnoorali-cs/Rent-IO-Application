"""Visits, tenancies and the rent record.

Every state change locks the rows it reads (SELECT … FOR UPDATE), so two taps at the same moment
can't both succeed, and writes its notification in the same transaction.
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import exceptions

from common.exceptions import Conflict
from common.images import reencode_picture, validate_picture
from communication.notify import notify
from listings.models import Property, PropertyStatus
from listings.serializers import listing_title

from .models import (InstallmentStatus, RentInstallment, RentPayment, RentPaymentMethod, RentPaymentStatus, Tenancy,
                     TenancyStatus, VisitRequest, VisitStatus)

OPEN_VISITS = (VisitStatus.REQUESTED, VisitStatus.SCHEDULED)
CANDIDATE_VISITS = (VisitStatus.REQUESTED, VisitStatus.SCHEDULED, VisitStatus.COMPLETED)
VISIT_MAX_DAYS_AHEAD = 60
REMINDER_EVERY = timedelta(hours=24)
RECEIPT_MAX_BYTES = 10 * 1024 * 1024


def today() -> date:
    return timezone.localdate()  # Asia/Karachi, not UTC


def effective_status(inst: RentInstallment) -> str:
    """An 'upcoming' month whose due date has arrived counts as 'due' even before the nightly job runs."""
    if inst.status == InstallmentStatus.UPCOMING and inst.due_date <= today():
        return InstallmentStatus.DUE
    return inst.status


def add_months(d: date, n: int) -> date:
    """First of the month n months after d (d is always the 1st)."""
    y, m = divmod(d.month - 1 + n, 12)
    return date(d.year + y, m + 1, 1)


def month_name(d: date) -> str:
    return d.strftime("%B %Y")


# ================================================================ visits

def request_visit(user, prop: Property, *, preferred_date: date, preferred_slot: str, note: str) -> VisitRequest:
    if prop.status != PropertyStatus.APPROVED:
        raise exceptions.NotFound()
    if prop.owner_id == user.pk:
        raise exceptions.PermissionDenied("You can't request a visit to your own listing.")
    if not today() <= preferred_date <= today() + timedelta(days=VISIT_MAX_DAYS_AHEAD):
        raise exceptions.ValidationError({"preferred_date": [f"Choose a date in the next {VISIT_MAX_DAYS_AHEAD} days."]})
    try:
        with transaction.atomic():
            visit = VisitRequest.objects.create(property=prop, requester=user, preferred_date=preferred_date,
                                                preferred_slot=preferred_slot, note=note)
            notify(prop.owner, "visit_request", "Visit request",
                   f"{user.full_name} wants to visit your {listing_title(prop)}", actor=user, property=prop,
                   visit_request=visit)
    except IntegrityError:
        raise Conflict("You already have an open visit request for this listing.", code="visit_already_requested")
    return visit


def _locked_visit(visit_id: int) -> VisitRequest:
    return VisitRequest.objects.select_for_update().select_related("property", "requester").get(pk=visit_id)


def schedule_visit(visit: VisitRequest, *, when) -> VisitRequest:
    if when <= timezone.now():
        raise exceptions.ValidationError({"scheduled_at": ["Choose a time in the future."]})
    with transaction.atomic():
        visit = _locked_visit(visit.pk)
        if visit.status not in OPEN_VISITS:
            raise Conflict(f"A {visit.status} visit can't be scheduled.", code="invalid_transition")
        visit.status, visit.scheduled_at, visit.responded_at = VisitStatus.SCHEDULED, when, timezone.now()
        visit.save(update_fields=["status", "scheduled_at", "responded_at", "updated_at"])
        local = timezone.localtime(when).strftime("%a %d %b, %I:%M %p")
        notify(visit.requester, "visit_scheduled", "Visit set", f"{listing_title(visit.property)}: {local}",
               actor=visit.property.owner, property=visit.property, visit_request=visit)
    return visit


def decline_visit(visit: VisitRequest) -> VisitRequest:
    with transaction.atomic():
        visit = _locked_visit(visit.pk)
        if visit.status != VisitStatus.REQUESTED:
            raise Conflict(f"A {visit.status} visit can't be declined.", code="invalid_transition")
        visit.status, visit.responded_at = VisitStatus.DECLINED, timezone.now()
        visit.save(update_fields=["status", "responded_at", "updated_at"])
        notify(visit.requester, "visit_declined", "Visit declined", listing_title(visit.property),
               actor=visit.property.owner, property=visit.property, visit_request=visit)
    return visit


def cancel_visit(visit: VisitRequest, by) -> VisitRequest:
    with transaction.atomic():
        visit = _locked_visit(visit.pk)
        if visit.status not in OPEN_VISITS:
            raise Conflict(f"A {visit.status} visit can't be cancelled.", code="invalid_transition")
        _cancel(visit, by)
    return visit


def _cancel(visit: VisitRequest, by) -> None:
    visit.status, visit.cancelled_by, visit.cancelled_at = VisitStatus.CANCELLED, by, timezone.now()
    visit.save(update_fields=["status", "cancelled_by", "cancelled_at", "updated_at"])
    other = visit.requester if by.pk == visit.property.owner_id else visit.property.owner
    notify(other, "visit_cancelled", "Visit cancelled", listing_title(visit.property), actor=by,
           property=visit.property, visit_request=visit)


# ================================================================ tenancies

def tenant_candidates(prop: Property) -> list[VisitRequest]:
    """People who asked to visit (latest request each), for the Mark as rented picker."""
    visits = (prop.visit_requests.filter(status__in=CANDIDATE_VISITS).select_related("requester")
              .order_by("requester_id", "-created_at").distinct("requester_id"))
    return sorted(visits, key=lambda v: v.created_at, reverse=True)


def start_tenancy(prop: Property, *, visit: VisitRequest, monthly_rent, due_day: int, start_month: date,
                  months: int) -> Tenancy:
    end_month = add_months(start_month, months - 1)
    with transaction.atomic():
        prop = Property.objects.select_for_update().get(pk=prop.pk)
        if prop.status != PropertyStatus.APPROVED:
            raise Conflict("Only a live listing can be marked as rented.", code="not_live")
        visit = _locked_visit(visit.pk)
        if visit.property_id != prop.pk or visit.status not in CANDIDATE_VISITS:
            raise exceptions.ValidationError({"visit_request_id": ["Choose someone who asked to visit this listing."]})
        try:
            with transaction.atomic():
                tenancy = Tenancy.objects.create(
                    property=prop, landlord_id=prop.owner_id, tenant=visit.requester, visit_request=visit,
                    monthly_rent=monthly_rent, due_day=due_day, start_month=start_month, end_month=end_month)
        except IntegrityError:
            raise Conflict("This listing already has a tenancy in those months.", code="tenancy_overlap")

        RentInstallment.objects.bulk_create([
            RentInstallment(tenancy=tenancy, period_month=m, due_date=m.replace(day=due_day), amount_due=monthly_rent,
                            status=InstallmentStatus.DUE if m.replace(day=due_day) <= today() else InstallmentStatus.UPCOMING)
            for m in (add_months(start_month, i) for i in range(months))
        ])
        now = timezone.now()
        visit.status, visit.scheduled_at = VisitStatus.COMPLETED, visit.scheduled_at or now
        visit.responded_at = visit.responded_at or now
        visit.save(update_fields=["status", "scheduled_at", "responded_at", "updated_at"])
        for other in prop.visit_requests.select_for_update().filter(status__in=OPEN_VISITS).exclude(pk=visit.pk):
            _cancel(other, prop.owner)
        prop.status = PropertyStatus.RENTED
        prop.save(update_fields=["status", "updated_at"])
        notify(visit.requester, "tenancy_started", "You're the tenant",
               f"{listing_title(prop)} from {month_name(start_month)}, PKR {monthly_rent:,.0f}/month",
               actor=prop.owner, property=prop)
    return tenancy


def end_tenancy(tenancy: Tenancy, *, end_month: date) -> Tenancy:
    with transaction.atomic():
        tenancy = Tenancy.objects.select_for_update().select_related("property").get(pk=tenancy.pk)
        if tenancy.status != TenancyStatus.ACTIVE:
            raise Conflict("This tenancy has already ended.", code="not_active")
        if not tenancy.start_month <= end_month <= (tenancy.end_month or end_month):
            raise exceptions.ValidationError({"end_month": ["Choose a month within the tenancy."]})
        later = tenancy.installments.filter(period_month__gt=end_month)
        if later.filter(payments__isnull=False).exists():
            raise Conflict("Rent was already submitted for a month after that.", code="later_payments_exist")
        later.delete()
        tenancy.status, tenancy.end_month, tenancy.ended_at = TenancyStatus.ENDED, end_month, timezone.now()
        tenancy.save(update_fields=["status", "end_month", "ended_at", "updated_at"])
        prop = Property.objects.select_for_update().get(pk=tenancy.property_id)
        if prop.status == PropertyStatus.RENTED:
            prop.status = PropertyStatus.APPROVED  # listed again
            prop.save(update_fields=["status", "updated_at"])
    return tenancy


# ================================================================ rent record

def _store_receipt(upload):
    head = upload.read(5)
    upload.seek(0)
    if head == b"%PDF-":
        if upload.size > RECEIPT_MAX_BYTES:
            raise exceptions.ValidationError({"receipt": ["The receipt must be 10 MB or smaller."]})
        upload.name = f"{uuid.uuid4().hex}.pdf"
        return upload
    try:
        validate_picture(upload, max_bytes=RECEIPT_MAX_BYTES)
    except exceptions.ValidationError as exc:
        raise exceptions.ValidationError({"receipt": ["Upload a photo (JPEG/PNG/WebP) or a PDF of the receipt."]}) from exc
    return reencode_picture(upload, max_side=2000)


def submit_rent(user, inst: RentInstallment, *, method: str, paid_on: date, receipt=None) -> RentPayment:
    if paid_on > today():
        raise exceptions.ValidationError({"paid_on": ["Can't be in the future."]})
    if method == RentPaymentMethod.ONLINE and receipt is None:
        raise exceptions.ValidationError({"receipt": ["Attach the receipt or screenshot for an online payment."]})
    clean = _store_receipt(receipt) if (receipt is not None and method == RentPaymentMethod.ONLINE) else None
    with transaction.atomic():
        inst = RentInstallment.objects.select_for_update().select_related("tenancy__property", "tenancy__landlord",
                                                                           "tenancy__tenant").get(pk=inst.pk)
        tenancy = inst.tenancy
        if tenancy.status != TenancyStatus.ACTIVE:
            raise Conflict("This tenancy has ended.", code="not_active")
        if inst.status not in (InstallmentStatus.UPCOMING, InstallmentStatus.DUE):
            raise Conflict("This month is already paid or waiting for confirmation.", code="already_submitted")
        online = method == RentPaymentMethod.ONLINE
        payment = RentPayment(tenancy=tenancy, installment=inst, submitted_by=user, method=method,
                              amount=inst.amount_due, paid_on=paid_on,
                              status=RentPaymentStatus.CONFIRMED if online else RentPaymentStatus.PENDING)
        if clean is not None:
            payment.receipt.save(clean.name, clean, save=False)
        try:
            payment.save()  # trigger: month becomes Paid (online) or Awaiting (cash)
        except Exception:
            if payment.receipt:
                payment.receipt.storage.delete(payment.receipt.name)
            raise
        what = f"{month_name(inst.period_month)} rent"
        if online:
            notify(tenancy.landlord, "payment_confirmed", "Rent paid online",
                   f"{user.full_name} paid {what} (receipt attached)", actor=user, property=tenancy.property,
                   rent_installment=inst)
        else:
            notify(tenancy.landlord, "cash_payment_to_confirm", "Confirm cash payment",
                   f"{user.full_name} marked {what} as paid in cash", actor=user, property=tenancy.property,
                   rent_installment=inst)
    return payment


def review_cash(payment: RentPayment, *, received: bool, by) -> RentPayment:
    with transaction.atomic():
        payment = (RentPayment.objects.select_for_update()
                   .select_related("installment", "tenancy__tenant", "tenancy__property").get(pk=payment.pk))
        if payment.status != RentPaymentStatus.PENDING:
            raise Conflict("This payment was already answered.", code="already_reviewed")
        payment.status = RentPaymentStatus.CONFIRMED if received else RentPaymentStatus.REJECTED
        payment.reviewed_by, payment.reviewed_at = by, timezone.now()
        payment.save(update_fields=["status", "reviewed_by", "reviewed_at"])  # trigger updates the month
        what = f"{month_name(payment.installment.period_month)} rent"
        if received:
            notify(payment.tenancy.tenant, "payment_confirmed", "Payment confirmed", f"{what} marked Paid",
                   actor=by, property=payment.tenancy.property, rent_installment=payment.installment)
        else:
            notify(payment.tenancy.tenant, "payment_rejected", "Payment not received",
                   f"Your landlord didn't receive {what}. Please pay or contact them.", actor=by,
                   property=payment.tenancy.property, rent_installment=payment.installment)
    return payment


def send_reminder(inst: RentInstallment, by) -> None:
    from communication.models import Notification

    with transaction.atomic():
        inst = RentInstallment.objects.select_for_update().select_related("tenancy__tenant", "tenancy__property").get(pk=inst.pk)
        if inst.tenancy.status != TenancyStatus.ACTIVE or effective_status(inst) != InstallmentStatus.DUE:
            raise Conflict("You can only remind about a month that is due.", code="not_due")
        last = (Notification.objects.filter(rent_installment=inst, type="rent_reminder")
                .order_by("-created_at").values_list("created_at", flat=True).first())
        if last and (wait := (last + REMINDER_EVERY - timezone.now()).total_seconds()) > 0:
            raise exceptions.Throttled(wait=wait, detail="You already sent a reminder for this month today.")
        notify(inst.tenancy.tenant, "rent_reminder", "Rent reminder",
               f"{month_name(inst.period_month)} rent of PKR {inst.amount_due:,.0f} is due", actor=by,
               property=inst.tenancy.property, rent_installment=inst)
