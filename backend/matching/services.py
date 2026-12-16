"""Requirements and matching.

The database narrows the candidates (same type, area, rent and size roughly in range);
matching.engine decides exact / partial / none. Matches are stored in requirement_matches,
which feeds the Home tags, "Suggested for you" and the match counts.
"""
from __future__ import annotations

from collections import defaultdict

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import exceptions

from common.exceptions import Conflict
from communication.notify import notify
from listings.models import Property, PropertyStatus
from listings.serializers import listing_title

from .engine import RENT_TOLERANCE, SIZE_TOLERANCE, evaluate
from .models import Requirement, RequirementArea, RequirementMatch, RequirementStatus

MAX_ACTIVE_REQUIREMENTS = 10


# ================================================================ requirements

def _check_limit(user, exclude_pk=None) -> None:
    active = Requirement.objects.filter(user=user, status=RequirementStatus.ACTIVE).exclude(pk=exclude_pk)
    if active.count() >= MAX_ACTIVE_REQUIREMENTS:
        raise Conflict(f"You can have up to {MAX_ACTIVE_REQUIREMENTS} active requirements. Pause or delete one first.",
                       code="requirement_limit")


def _validate(state: dict) -> None:
    errors = {}
    ptype = state["property_type"].code
    if state.get("portions") is not None and ptype != "house":
        errors["portions"] = ["Only for houses."]
    for low, high in (("size_min", "size_max"), ("budget_min", "budget_max")):
        if state.get(low) is not None and state.get(high) is not None and state[low] > state[high]:
            errors[low] = ["Must not be more than the maximum."]
    if errors:
        raise exceptions.ValidationError(errors)


def _set_areas(req: Requirement, areas) -> None:
    RequirementArea.objects.filter(requirement=req).delete()
    RequirementArea.objects.bulk_create([RequirementArea(requirement=req, area=a) for a in {a.pk: a for a in areas}.values()])


def create_requirement(user, data: dict) -> Requirement:
    areas = data.pop("areas", [])
    _validate(data)
    with transaction.atomic():
        _check_limit(user)
        req = Requirement.objects.create(user=user, **data)
        _set_areas(req, areas)
        match_requirement(req)
    return req


def update_requirement(req: Requirement, data: dict) -> Requirement:
    areas = data.pop("areas", None)
    state = {f: getattr(req, f) for f in ("property_type", "portions", "size_min", "size_max", "budget_min", "budget_max")}
    state.update(data)
    _validate(state)
    with transaction.atomic():
        if data.get("status") == RequirementStatus.ACTIVE and req.status != RequirementStatus.ACTIVE:
            _check_limit(req.user, exclude_pk=req.pk)
        for name, value in data.items():
            setattr(req, name, value)
        req.save()
        if areas is not None:
            _set_areas(req, areas)
        match_requirement(req)
    return req


# ================================================================ matching

def _rent_size_prefilter(req: Requirement) -> Q:
    q = Q()
    if req.budget_max is not None:
        q &= Q(monthly_rent__lte=req.budget_max * (1 + RENT_TOLERANCE))
    if req.size_min_sqft is not None:
        q &= Q(size_sqft__gte=req.size_min_sqft * (1 - SIZE_TOLERANCE))
    if req.size_max_sqft is not None:
        q &= Q(size_sqft__lte=req.size_max_sqft * (1 + SIZE_TOLERANCE))
    return q


def match_requirement(req: Requirement) -> int:
    """Recompute all matches of one requirement (after create / edit). No notifications: the user is looking."""
    req.refresh_from_db(fields=["size_min_sqft", "size_max_sqft"])  # generated columns
    RequirementMatch.objects.filter(requirement=req).delete()
    if req.status != RequirementStatus.ACTIVE:
        return 0
    area_ids = set(RequirementArea.objects.filter(requirement=req).values_list("area_id", flat=True))
    candidates = (Property.objects.filter(status=PropertyStatus.APPROVED, property_type_id=req.property_type_id)
                  .exclude(owner_id=req.user_id).filter(_rent_size_prefilter(req)))
    if area_ids:
        candidates = candidates.filter(area_id__in=area_ids)
    rows = [RequirementMatch(requirement=req, property=prop, match_type=m.type, mismatches=m.mismatches)
            for prop in candidates.iterator(chunk_size=500) if (m := evaluate(req, prop, area_ids))]
    RequirementMatch.objects.bulk_create(rows)
    return len(rows)


def match_listing(prop: Property, *, notify_users: bool = True) -> int:
    """Recompute who a listing matches (after approval or a rent change) and tell new matches once."""
    already_told = dict(RequirementMatch.objects.filter(property=prop, notified_at__isnull=False)
                        .values_list("requirement_id", "notified_at"))
    RequirementMatch.objects.filter(property=prop).delete()
    if prop.status != PropertyStatus.APPROVED:
        return 0
    requirements = (Requirement.objects.filter(status=RequirementStatus.ACTIVE, property_type_id=prop.property_type_id)
                    .exclude(user_id=prop.owner_id)
                    .filter(Q(requirementarea__isnull=True) | Q(requirementarea__area_id=prop.area_id))
                    .distinct().select_related("user"))
    area_map = defaultdict(set)
    for req_id, area_id in RequirementArea.objects.filter(requirement__in=requirements).values_list("requirement_id", "area_id"):
        area_map[req_id].add(area_id)

    now, rows, best_per_user = timezone.now(), [], {}
    for req in requirements:
        if not (m := evaluate(req, prop, area_map[req.pk])):
            continue
        told = already_told.get(req.pk)
        rows.append(RequirementMatch(requirement=req, property=prop, match_type=m.type, mismatches=m.mismatches,
                                     notified_at=told or (now if notify_users else None)))
        if notify_users and not told:
            current = best_per_user.get(req.user_id)
            if current is None or (m.type == "exact" and current[1] != "exact"):
                best_per_user[req.user_id] = (req.user, m.type)
    RequirementMatch.objects.bulk_create(rows)

    title, area = listing_title(prop), prop.area.name if prop.area_id else ""
    for user, kind in best_per_user.values():  # one notification per person, even with several requirements
        notify(user, "new_match", f"New {kind} match", f"{title}, {area}".strip(", "), property=prop)
    return len(rows)
