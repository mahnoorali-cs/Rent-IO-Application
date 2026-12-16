"""Reusable querysets. Every list is built in one SQL query (subqueries, no N+1)."""
from django.db.models import (BooleanField, Case, CharField, Count, Exists, IntegerField, JSONField, OuterRef, Q,
                              Subquery, Value, When)
from django.db.models.functions import Coalesce
from django.utils import timezone

from matching.models import RequirementMatch
from rentals.models import Tenancy, VisitRequest

from .models import Favourite, Property, PropertyMedia, PropertyStatus

OPEN_VISIT_STATUSES = ["requested", "scheduled"]


def _photos():
    return PropertyMedia.objects.filter(property=OuterRef("pk"), media_type="photo")


def with_card_data(queryset, user, requirement=None):
    """Adds what a listing card needs: cover photo, photo count, video, boost flag, favourite and match."""
    now = timezone.now()
    photo_count = _photos().order_by().values("property").annotate(n=Count("id")).values("n")
    queryset = queryset.select_related("area__city", "society").annotate(
        cover_photo=Subquery(_photos().order_by("sort_order", "id").values("file")[:1]),
        photo_count=Coalesce(Subquery(photo_count, output_field=IntegerField()), 0),
        has_video=Exists(PropertyMedia.objects.filter(property=OuterRef("pk"), media_type="video")),
        is_boosted=Case(When(boosted_until__gt=now, then=True), default=False, output_field=BooleanField()),
    )
    if user is not None and user.is_authenticated:
        if requirement is not None:  # one requirement's matches page
            matches = RequirementMatch.objects.filter(property=OuterRef("pk"), requirement=requirement)
        else:
            matches = RequirementMatch.objects.filter(
                property=OuterRef("pk"), requirement__user=user, requirement__status="active",
            ).order_by("match_type")  # "exact" sorts before "partial"
        queryset = queryset.annotate(
            is_favourite=Exists(Favourite.objects.filter(user=user, property=OuterRef("pk"))),
            match_type=Subquery(matches.values("match_type")[:1]),
            match_mismatches=Subquery(matches.values("mismatches")[:1]),
        )
    else:
        queryset = queryset.annotate(is_favourite=Value(False, output_field=BooleanField()),
                                     match_type=Value(None, output_field=CharField()),
                                     match_mismatches=Value(None, output_field=JSONField()))
    return queryset


def public_listings(user=None):
    """Live listings for Home, filters and sort: boosted first, then newest."""
    qs = Property.objects.filter(status=PropertyStatus.APPROVED)
    return with_card_data(qs, user).order_by("-is_boosted", "-approved_at", "-id")


def owner_listings(user):
    """My properties: everything except archived, with visit and tenancy info for the buttons."""
    active_tenancy = Tenancy.objects.filter(property=OuterRef("pk"), status="active")
    open_visits = (VisitRequest.objects.filter(property=OuterRef("pk"), status__in=OPEN_VISIT_STATUSES)
                   .order_by().values("property").annotate(n=Count("id")).values("n"))
    qs = Property.objects.filter(owner=user).exclude(status=PropertyStatus.ARCHIVED)
    return with_card_data(qs, user).annotate(
        open_visit_requests=Coalesce(Subquery(open_visits, output_field=IntegerField()), 0),
        tenancy_id=Subquery(active_tenancy.values("id")[:1]),
        tenant_name=Subquery(active_tenancy.values("tenant__full_name")[:1]),
    ).order_by("-created_at", "-id")


def favourite_listings(user):
    saved = Favourite.objects.filter(user=user, property=OuterRef("pk"))
    qs = Property.objects.filter(favourited_by__user=user)
    return with_card_data(qs, user).annotate(saved_at=Subquery(saved.values("created_at")[:1])).order_by("-saved_at")


def suggested_listings(user, limit: int = 20):
    """Listings matching the user's active requirements, exact matches first."""
    qs = public_listings(user).filter(match_type__isnull=False).exclude(owner=user)
    return qs.order_by("match_type", "-is_boosted", "-approved_at")[:limit]


def visible_detail(user):
    """Public detail: live listings, plus any status for the owner."""
    condition = Q(status=PropertyStatus.APPROVED)
    if user is not None and user.is_authenticated:
        condition |= Q(owner=user)
    return with_card_data(Property.objects.filter(condition).exclude(status=PropertyStatus.ARCHIVED), user)
