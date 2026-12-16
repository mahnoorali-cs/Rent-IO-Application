"""Listing actions: drafts, editing, media, favourites, phone reveal, reports, approve/reject.

The database enforces the same rules (CHECK constraints, triggers); these functions check first
so the app gets a clear 400/409 message instead of a database error.
"""
from __future__ import annotations

import uuid

from django.db import transaction
from django.utils import timezone
from rest_framework import exceptions

from common.exceptions import Conflict
from common.images import reencode_picture

from .models import Favourite, MediaType, Property, PropertyMedia, PropertyReview, PropertyStatus, Report

MAX_PHOTOS = 10
PHOTO_MAX_SIDE = 2048
VIDEO_MAX_BYTES = 100 * 1024 * 1024
EDITABLE = {PropertyStatus.DRAFT, PropertyStatus.PENDING_PAYMENT, PropertyStatus.PENDING_REVIEW,
            PropertyStatus.REJECTED, PropertyStatus.APPROVED}
# Changing these on a live listing takes effect at once; anything else sends it back for review.
LIVE_EDITABLE_FIELDS = {"monthly_rent", "show_phone"}

TYPE_FIELDS = {
    "house": {"rent_scope", "total_portions", "total_storeys", "portion_position"},
    "hostel_room": {"room_type", "hostel_for", "has_attached_bath", "meals_included"},
    "shop": set(),
    "flat": set(),
}
REQUIRED_BY_TYPE = {
    "house": {"rent_scope", "total_portions", "total_storeys"},
    "hostel_room": {"room_type"},
    "shop": {"floor_level"},
    "flat": set(),
}
ALL_TYPE_FIELDS = set().union(*TYPE_FIELDS.values())


# ---------------------------------------------------------------- type rules

def validate_type_fields(state: dict) -> None:
    """Same rules as the database CHECKs, as friendly 400 errors. `state` is the listing after the change."""
    ptype = state["property_type"]
    errors = {}
    for field in REQUIRED_BY_TYPE.get(ptype, set()):
        if state.get(field) is None:
            errors[field] = ["This field is required for this property type."]
    for field in ALL_TYPE_FIELDS - TYPE_FIELDS.get(ptype, set()):
        if state.get(field) is not None:
            errors[field] = ["Not used for this property type; leave it empty."]
    if ptype == "house":
        if state.get("rent_scope") == "portion" and not state.get("portion_position"):
            errors["portion_position"] = ["Choose which portion you are renting."]
        if state.get("rent_scope") == "whole" and state.get("portion_position"):
            errors["portion_position"] = ["Only for a single portion."]
    society, area = state.get("society"), state.get("area")
    if society is not None and (area is None or society.area_id != area.pk):
        errors["society_id"] = ["This society is not in the chosen area."]
    if errors:
        raise exceptions.ValidationError(errors)


def _state(prop: Property, changes: dict) -> dict:
    fields = ALL_TYPE_FIELDS | {"floor_level", "area", "society"}
    state = {f: getattr(prop, f) for f in fields}
    state["property_type"] = prop.property_type_id
    state.update(changes)
    if "property_type" in changes and hasattr(changes["property_type"], "pk"):
        state["property_type"] = changes["property_type"].pk
    return state


# ---------------------------------------------------------------- drafts and editing

def create_draft(owner, data: dict) -> Property:
    state = {f: None for f in ALL_TYPE_FIELDS | {"floor_level", "area", "society"}}
    state.update(data)
    state["property_type"] = data["property_type"].pk
    validate_type_fields(state)
    return Property.objects.create(owner=owner, status=PropertyStatus.DRAFT, **data)


def update_listing(prop: Property, changes: dict) -> Property:
    if prop.status not in EDITABLE:
        raise Conflict("A rented or archived listing can't be edited.", code="not_editable")
    if "property_type" in changes and prop.status != PropertyStatus.DRAFT:
        raise exceptions.ValidationError({"property_type": ["The type can only be changed while it is a draft."]})
    changes = {k: v for k, v in changes.items() if getattr(prop, k) != v}
    if not changes:
        return prop
    validate_type_fields(_state(prop, changes))
    for field, value in changes.items():
        setattr(prop, field, value)
    if prop.status == PropertyStatus.APPROVED and set(changes) - LIVE_EDITABLE_FIELDS:
        _back_to_review(prop)
    with transaction.atomic():
        prop.save()
        if prop.status == PropertyStatus.APPROVED and "monthly_rent" in changes:
            from matching.services import match_listing
            match_listing(prop, notify_users=False)  # rent changed on a live listing: refresh its matches
    return prop


def _back_to_review(prop: Property) -> None:
    prop.status = PropertyStatus.PENDING_REVIEW
    prop.submitted_at = timezone.now()


def delete_listing(prop: Property) -> None:
    """Drafts are deleted; other listings are archived so history (payments, reviews) stays."""
    if prop.status == PropertyStatus.RENTED:
        raise Conflict("End the tenancy before removing a rented listing.", code="listing_rented")
    if prop.status == PropertyStatus.DRAFT:
        files = [(m.file.storage, m.file.name) for m in prop.media.all()]
        prop.delete()
        transaction.on_commit(lambda: [storage.delete(name) for storage, name in files])
    else:
        prop.status = PropertyStatus.ARCHIVED
        prop.save(update_fields=["status", "updated_at"])


def set_availability(prop: Property, available: bool) -> Property:
    """Hide a live listing from search, or show it again. Only live listings can be hidden, and a hidden
    listing can't be edited, so showing it again never skips a review."""
    with transaction.atomic():
        prop = Property.objects.select_for_update().get(pk=prop.pk)
        wanted_from, to = ((PropertyStatus.HIDDEN, PropertyStatus.APPROVED) if available
                           else (PropertyStatus.APPROVED, PropertyStatus.HIDDEN))
        if prop.status != wanted_from:
            raise Conflict("Only a live listing can be hidden, and only a hidden one shown again.",
                           code="invalid_transition")
        prop.status = to
        prop.save(update_fields=["status", "updated_at"])
        from matching.services import match_listing
        match_listing(prop, notify_users=False)   # hidden → its matches are cleared; shown again → recomputed
    return prop


# ---------------------------------------------------------------- photos and video

def _sniff_video(upload) -> str:
    """Accept only MP4 / MOV (ISO media) files, judged by their bytes, not their name."""
    head = upload.read(12)
    upload.seek(0)
    if len(head) < 12 or head[4:8] not in {b"ftyp", b"moov", b"mdat", b"wide", b"free"}:
        raise exceptions.ValidationError({"file": ["Upload an MP4 or MOV video."]})
    return "video/quicktime" if head[8:12] == b"qt  " else "video/mp4"


def add_media(prop: Property, upload, media_type: str) -> PropertyMedia:
    if prop.status not in EDITABLE:
        raise Conflict("A rented or archived listing can't be edited.", code="not_editable")
    if media_type == MediaType.PHOTO:
        content = reencode_picture(upload, max_side=PHOTO_MAX_SIDE, quality=82)  # before the lock: slow work
        mime = "image/webp"
    else:
        if upload.size > VIDEO_MAX_BYTES:
            raise exceptions.ValidationError({"file": ["The video must be 100 MB or smaller."]})
        mime = _sniff_video(upload)
        content = upload
        content.name = f"{uuid.uuid4().hex}.{'mov' if mime == 'video/quicktime' else 'mp4'}"

    with transaction.atomic():
        Property.objects.select_for_update().get(pk=prop.pk)  # one upload at a time per listing
        existing = prop.media.filter(media_type=media_type).count()
        if media_type == MediaType.PHOTO and existing >= MAX_PHOTOS:
            raise Conflict(f"A listing can have at most {MAX_PHOTOS} photos.", code="photo_limit")
        if media_type == MediaType.VIDEO and existing:
            raise Conflict("A listing can have one video. Remove the old one first.", code="video_limit")
        media = PropertyMedia(property=prop, media_type=media_type, mime_type=mime, size_bytes=content.size,
                              sort_order=existing if media_type == MediaType.PHOTO else 0)
        media.file.save(f"{prop.public_id}/{content.name}", content, save=False)
        try:
            media.save()
            if prop.status == PropertyStatus.APPROVED:
                _back_to_review(prop)
                prop.save(update_fields=["status", "submitted_at", "updated_at"])
        except Exception:
            media.file.storage.delete(media.file.name)  # no orphan file if the row is refused
            raise
    return media


def _renumber_photos(prop: Property, ordered: list[PropertyMedia]) -> None:
    for index, item in enumerate(ordered):
        item.sort_order = index
    PropertyMedia.objects.bulk_update(ordered, ["sort_order"])


def move_photo(prop: Property, media: PropertyMedia, position: int) -> PropertyMedia:
    if media.media_type != MediaType.PHOTO:
        raise exceptions.ValidationError({"sort_order": ["Only photos have an order."]})
    with transaction.atomic():
        photos = list(prop.media.select_for_update().filter(media_type=MediaType.PHOTO).order_by("sort_order", "id"))
        photos.remove(next(p for p in photos if p.pk == media.pk))
        photos.insert(min(position, len(photos)), media)
        _renumber_photos(prop, photos)
    media.refresh_from_db()
    return media


def delete_media(prop: Property, media: PropertyMedia) -> None:
    if prop.status not in EDITABLE:
        raise Conflict("A rented or archived listing can't be edited.", code="not_editable")
    with transaction.atomic():
        storage, name = media.file.storage, media.file.name
        media.delete()
        _renumber_photos(prop, list(prop.media.filter(media_type=MediaType.PHOTO).order_by("sort_order", "id")))
        if prop.status == PropertyStatus.APPROVED:
            _back_to_review(prop)
            prop.save(update_fields=["status", "submitted_at", "updated_at"])
        transaction.on_commit(lambda: storage.delete(name))


# ---------------------------------------------------------------- browsing actions

def reveal_phone(prop: Property) -> str:
    if not prop.show_phone:
        raise exceptions.PermissionDenied("The landlord chose chat only.", code="phone_hidden")
    return prop.owner.phone


def add_favourite(user, prop: Property) -> None:
    Favourite.objects.get_or_create(user=user, property=prop)


def remove_favourite(user, prop: Property) -> None:
    Favourite.objects.filter(user=user, property=prop).delete()


def create_report(reporter, *, reason: str, details: str, prop: Property | None, reported_user) -> Report:
    if prop is not None and prop.owner_id == reporter.pk:
        raise exceptions.ValidationError({"property_id": ["You can't report your own listing."]})
    if reported_user is not None and reported_user.pk == reporter.pk:
        raise exceptions.ValidationError({"reported_user_id": ["You can't report yourself."]})
    return Report.objects.create(reporter=reporter, reason=reason, details=details, property=prop,
                                 reported_user=reported_user)


# ---------------------------------------------------------------- staff decisions (Django admin)

def approve_listing(prop: Property, reviewer) -> None:
    from communication.notify import notify
    from matching.services import match_listing

    with transaction.atomic():
        prop.status, prop.rejection_reason, prop.approved_at = PropertyStatus.APPROVED, None, timezone.now()
        prop.save(update_fields=["status", "rejection_reason", "approved_at", "updated_at"])
        PropertyReview.objects.create(property=prop, reviewer=reviewer, decision="approved")
        notify(prop.owner, "listing_approved", "Listing approved", f"{_title(prop)} is now live", actor=reviewer,
               property=prop)
        match_listing(prop)  # tells people whose requirements match


def reject_listing(prop: Property, reviewer, reason: str) -> None:
    from communication.notify import notify

    with transaction.atomic():
        prop.status, prop.rejection_reason = PropertyStatus.REJECTED, reason
        prop.save(update_fields=["status", "rejection_reason", "updated_at"])
        PropertyReview.objects.create(property=prop, reviewer=reviewer, decision="rejected", reason=reason)
        notify(prop.owner, "listing_rejected", "Listing rejected", f"{_title(prop)}: {reason}", actor=reviewer,
               property=prop)


def _title(prop: Property) -> str:
    from .serializers import listing_title
    return listing_title(prop)
