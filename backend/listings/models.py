import uuid

from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.db import models
from django.db.models import F, Q

from common.models import SizeUnit, TimeStampedModel, in_choices, sqft_expression


# ================================================================ locations

class City(models.Model):
    name = models.CharField(max_length=80, unique=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "cities"
        verbose_name_plural = "cities"
        ordering = ["name"]
        indexes = [GinIndex(fields=["name"], opclasses=["gin_trgm_ops"], name="cities_name_trgm")]

    def __str__(self):
        return self.name


class Area(models.Model):
    city = models.ForeignKey(City, on_delete=models.RESTRICT, related_name="areas")
    name = models.CharField(max_length=120)

    class Meta:
        db_table = "areas"
        ordering = ["name"]
        indexes = [GinIndex(fields=["name"], opclasses=["gin_trgm_ops"], name="areas_name_trgm")]
        constraints = [models.UniqueConstraint(fields=["city", "name"], name="areas_city_name_uniq")]

    def __str__(self):
        return f"{self.name}, {self.city}"


class Society(models.Model):
    area = models.ForeignKey(Area, on_delete=models.RESTRICT, related_name="societies")
    name = models.CharField(max_length=120)

    class Meta:
        db_table = "societies"
        verbose_name_plural = "societies"
        ordering = ["name"]
        indexes = [GinIndex(fields=["name"], opclasses=["gin_trgm_ops"], name="societies_name_trgm")]
        constraints = [
            models.UniqueConstraint(fields=["area", "name"], name="societies_area_name_uniq"),
            models.UniqueConstraint(fields=["id", "area"], name="societies_id_area_uniq"),  # target of a composite FK
        ]

    def __str__(self):
        return self.name


# ================================================================ property types

class PropertyCategory(models.TextChoices):
    RESIDENTIAL = "residential", "Residential"
    COMMERCIAL = "commercial", "Commercial"


class PropertyType(models.Model):
    """house, hostel_room, flat (residential) · shop (commercial)."""

    code = models.SlugField(max_length=20, primary_key=True)
    category = models.CharField(max_length=11, choices=PropertyCategory.choices)
    name = models.CharField(max_length=40)
    sort_order = models.SmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "property_types"
        ordering = ["sort_order"]
        constraints = [in_choices("category", PropertyCategory, "property_types_category_chk")]

    def __str__(self):
        return self.name


# ================================================================ properties (listings)

class RentScope(models.TextChoices):
    WHOLE = "whole", "Whole house"
    PORTION = "portion", "One portion"


class PortionPosition(models.TextChoices):
    LOWER = "lower", "Lower portion"
    MIDDLE = "middle", "Middle portion"
    UPPER = "upper", "Upper portion"


class RoomType(models.TextChoices):
    SINGLE = "single", "Single room"
    SHARED = "shared", "Shared room"


class HostelFor(models.TextChoices):
    BOYS = "boys", "Boys"
    GIRLS = "girls", "Girls"
    MIXED = "mixed", "Mixed"


class Furnishing(models.TextChoices):
    UNFURNISHED = "unfurnished", "Unfurnished"
    SEMI_FURNISHED = "semi_furnished", "Semi-furnished"
    FURNISHED = "furnished", "Furnished"


class PropertyStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    PENDING_PAYMENT = "pending_payment", "Waiting for payment"
    PENDING_REVIEW = "pending_review", "Pending"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    RENTED = "rented", "Rented"
    HIDDEN = "hidden", "Hidden from search"   # live listing the owner took out of search for a while
    ARCHIVED = "archived", "Archived"


class Property(TimeStampedModel):
    """One listing. Screens: Post property 1-3, Home, Property details, My properties."""

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.RESTRICT, related_name="properties")
    property_type = models.ForeignKey(PropertyType, on_delete=models.RESTRICT, db_column="property_type",
                                      related_name="properties")

    # step 1: depends on the type
    rent_scope = models.CharField(max_length=7, choices=RentScope.choices, null=True, blank=True)
    total_portions = models.PositiveSmallIntegerField(null=True, blank=True)
    total_storeys = models.PositiveSmallIntegerField(null=True, blank=True)
    portion_position = models.CharField(max_length=6, choices=PortionPosition.choices, null=True, blank=True)
    room_type = models.CharField(max_length=6, choices=RoomType.choices, null=True, blank=True)
    hostel_for = models.CharField(max_length=5, choices=HostelFor.choices, null=True, blank=True)
    has_attached_bath = models.BooleanField(null=True, blank=True)
    meals_included = models.BooleanField(null=True, blank=True)
    floor_level = models.SmallIntegerField(null=True, blank=True, help_text="-1 basement, 0 ground, 1 first…")

    # step 2: location and details (city comes from area). Area, size and rent may be empty only in a draft.
    area = models.ForeignKey(Area, null=True, blank=True, on_delete=models.RESTRICT, related_name="properties")
    society = models.ForeignKey(Society, null=True, blank=True, on_delete=models.RESTRICT, related_name="properties")
    address_line = models.CharField(max_length=255, blank=True, default="")
    size_value = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    size_unit = models.CharField(max_length=5, choices=SizeUnit.choices, null=True, blank=True)
    size_sqft = models.GeneratedField(
        expression=sqft_expression("size_value"),
        output_field=models.DecimalField(max_digits=12, decimal_places=2),
        db_persist=True,
    )
    bedrooms = models.PositiveSmallIntegerField(null=True, blank=True)
    bathrooms = models.PositiveSmallIntegerField(null=True, blank=True)
    furnishing = models.CharField(max_length=14, choices=Furnishing.choices, null=True, blank=True)
    has_parking = models.BooleanField(default=False)
    description = models.TextField(blank=True, default="", max_length=5000)

    # step 3: price and contact
    monthly_rent = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    show_phone = models.BooleanField(default=True)
    is_free_listing = models.BooleanField(default=False)

    # lifecycle
    status = models.CharField(max_length=15, choices=PropertyStatus.choices, default=PropertyStatus.DRAFT)
    rejection_reason = models.CharField(max_length=500, null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    boosted_until = models.DateTimeField(null=True, blank=True, editable=False,
                                         help_text="Kept in sync by a database trigger from boosts")

    class Meta:
        db_table = "properties"
        verbose_name_plural = "properties"
        indexes = [
            models.Index(fields=["owner", "-created_at"], name="properties_owner_idx"),
            models.Index(fields=["society", "area"], name="properties_society_idx"),
            # Home feed, filters and sort only search live listings, so these are partial
            models.Index(fields=["area", "property_type", "monthly_rent"], name="properties_feed_area_idx",
                         condition=Q(status="approved")),
            models.Index(fields=["property_type", "monthly_rent"], name="properties_feed_type_idx",
                         condition=Q(status="approved")),
            models.Index(fields=["-approved_at"], name="properties_feed_new_idx", condition=Q(status="approved")),
            models.Index(fields=["size_sqft"], name="properties_feed_size_idx", condition=Q(status="approved")),
            models.Index(F("boosted_until").desc(nulls_last=True), name="properties_feed_boost_idx",
                         condition=Q(status="approved")),
            models.Index(fields=["submitted_at"], name="properties_review_queue_idx",
                         condition=Q(status="pending_review")),
        ]
        constraints = [
            models.UniqueConstraint(fields=["id", "owner"], name="properties_id_owner_uniq"),
            models.UniqueConstraint(fields=["owner"], condition=Q(is_free_listing=True),
                                    name="properties_one_free_per_owner"),
            in_choices("rent_scope", RentScope, "properties_rent_scope_chk", allow_null=True),
            in_choices("portion_position", PortionPosition, "properties_portion_position_chk", allow_null=True),
            in_choices("room_type", RoomType, "properties_room_type_chk", allow_null=True),
            in_choices("hostel_for", HostelFor, "properties_hostel_for_chk", allow_null=True),
            in_choices("furnishing", Furnishing, "properties_furnishing_chk", allow_null=True),
            in_choices("size_unit", SizeUnit, "properties_size_unit_chk", allow_null=True),
            models.CheckConstraint(
                condition=Q(status="draft")
                | Q(area__isnull=False, size_value__isnull=False, size_unit__isnull=False, monthly_rent__isnull=False),
                name="properties_complete_chk"),
            in_choices("status", PropertyStatus, "properties_status_chk"),
            models.CheckConstraint(condition=Q(size_value__gt=0), name="properties_size_chk"),
            models.CheckConstraint(condition=Q(monthly_rent__gt=0), name="properties_rent_chk"),
            models.CheckConstraint(condition=Q(total_portions__gte=1, total_portions__lte=10) | Q(total_portions__isnull=True),
                                   name="properties_total_portions_chk"),
            models.CheckConstraint(condition=Q(total_storeys__gte=1, total_storeys__lte=20) | Q(total_storeys__isnull=True),
                                   name="properties_total_storeys_chk"),
            models.CheckConstraint(condition=Q(floor_level__gte=-3, floor_level__lte=150) | Q(floor_level__isnull=True),
                                   name="properties_floor_level_chk"),
            models.CheckConstraint(condition=Q(bedrooms__lte=30) | Q(bedrooms__isnull=True), name="properties_bedrooms_chk"),
            models.CheckConstraint(condition=Q(bathrooms__lte=30) | Q(bathrooms__isnull=True), name="properties_bathrooms_chk"),
            # per-type rules (Post property step 1)
            models.CheckConstraint(
                condition=~Q(property_type="house")
                | Q(rent_scope__isnull=False, total_portions__isnull=False, total_storeys__isnull=False),
                name="properties_house_chk"),
            models.CheckConstraint(
                condition=Q(property_type="house")
                | Q(rent_scope__isnull=True, total_portions__isnull=True, total_storeys__isnull=True),
                name="properties_house_only_chk"),
            models.CheckConstraint(
                condition=Q(rent_scope="portion", portion_position__isnull=False)
                | (~Q(rent_scope="portion") & Q(portion_position__isnull=True))
                | Q(rent_scope__isnull=True, portion_position__isnull=True),
                name="properties_portion_chk"),
            models.CheckConstraint(
                condition=Q(property_type="hostel_room", room_type__isnull=False)
                | (~Q(property_type="hostel_room") & Q(room_type__isnull=True)),
                name="properties_hostel_chk"),
            models.CheckConstraint(
                condition=Q(property_type="hostel_room")
                | Q(hostel_for__isnull=True, has_attached_bath__isnull=True, meals_included__isnull=True),
                name="properties_hostel_only_chk"),
            models.CheckConstraint(condition=~Q(property_type="shop") | Q(floor_level__isnull=False),
                                   name="properties_shop_floor_chk"),
            # lifecycle rules
            models.CheckConstraint(condition=Q(status__in=["draft", "pending_payment"]) | Q(submitted_at__isnull=False),
                                   name="properties_submitted_chk"),
            models.CheckConstraint(condition=~Q(status__in=["approved", "rented", "hidden"]) | Q(approved_at__isnull=False),
                                   name="properties_approved_chk"),
            models.CheckConstraint(
                condition=Q(status="rejected", rejection_reason__isnull=False)
                | (~Q(status="rejected") & Q(rejection_reason__isnull=True)),
                name="properties_rejected_chk"),
        ]

    def __str__(self):
        return f"{self.property_type} · {self.area}"


class MediaType(models.TextChoices):
    PHOTO = "photo", "Photo"
    VIDEO = "video", "Video"


class PropertyMedia(models.Model):
    """Max 10 photos (positions 0-9) + 1 optional video. The 10-photo limit is a database trigger."""

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="media")
    media_type = models.CharField(max_length=5, choices=MediaType.choices)
    file = models.FileField(upload_to="properties/", max_length=255, unique=True, db_column="storage_key")
    mime_type = models.CharField(max_length=50)
    size_bytes = models.PositiveIntegerField()
    duration_seconds = models.PositiveSmallIntegerField(null=True, blank=True)
    sort_order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "property_media"
        verbose_name_plural = "property media"
        ordering = ["sort_order", "id"]
        indexes = [models.Index(fields=["property", "media_type", "sort_order"], name="property_media_order_idx")]
        constraints = [
            in_choices("media_type", MediaType, "property_media_type_chk"),
            models.UniqueConstraint(fields=["property"], condition=Q(media_type="video"),
                                    name="property_media_one_video_uniq"),
            models.CheckConstraint(condition=Q(sort_order__lte=9), name="property_media_sort_chk"),
            models.CheckConstraint(condition=Q(size_bytes__gt=0, size_bytes__lte=104857600), name="property_media_size_chk"),
            models.CheckConstraint(
                condition=Q(mime_type__in=["image/jpeg", "image/png", "image/webp", "video/mp4", "video/quicktime"]),
                name="property_media_mime_type_chk"),
            models.CheckConstraint(
                condition=Q(media_type="photo", mime_type__startswith="image/")
                | Q(media_type="video", mime_type__startswith="video/"),
                name="property_media_mime_chk"),
            models.CheckConstraint(condition=Q(media_type="video") | Q(duration_seconds__isnull=True),
                                   name="property_media_duration_chk"),
        ]


class ReviewDecision(models.TextChoices):
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"


class PropertyReview(models.Model):
    """Admin approve / reject history, kept across "Edit and resubmit"."""

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="reviews")
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.RESTRICT, related_name="+")
    decision = models.CharField(max_length=8, choices=ReviewDecision.choices)
    reason = models.CharField(max_length=500, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "property_reviews"
        indexes = [models.Index(fields=["property", "-created_at"], name="property_reviews_property_idx")]
        constraints = [
            in_choices("decision", ReviewDecision, "property_reviews_decision_chk"),
            models.CheckConstraint(condition=Q(decision="approved") | Q(reason__isnull=False),
                                   name="property_reviews_reason_chk"),
        ]


class Favourite(models.Model):
    pk = models.CompositePrimaryKey("user_id", "property_id")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="favourites")
    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="favourited_by")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "favourites"


# ================================================================ reports

class ReportReason(models.TextChoices):
    FAKE_LISTING = "fake_listing", "Fake or misleading listing"
    WRONG_DETAILS = "wrong_details", "Wrong price or details"
    ABUSIVE_USER = "abusive_user", "Abusive user"
    OTHER = "other", "Other"


class ReportStatus(models.TextChoices):
    OPEN = "open", "Open"
    IN_REVIEW = "in_review", "In review"
    RESOLVED = "resolved", "Resolved"
    DISMISSED = "dismissed", "Dismissed"


class Report(TimeStampedModel):
    """Report this listing (property set), about a user (reported_user set), or general (both empty)."""

    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reports_made")
    property = models.ForeignKey(Property, null=True, blank=True, on_delete=models.SET_NULL, related_name="reports")
    reported_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="reports_received")
    reason = models.CharField(max_length=13, choices=ReportReason.choices)
    details = models.CharField(max_length=2000, blank=True, default="")
    status = models.CharField(max_length=9, choices=ReportStatus.choices, default=ReportStatus.OPEN)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    resolved_at = models.DateTimeField(null=True, blank=True)
    admin_note = models.CharField(max_length=2000, blank=True, default="")

    class Meta:
        db_table = "reports"
        indexes = [models.Index(fields=["status", "created_at"], name="reports_queue_idx")]
        constraints = [
            in_choices("reason", ReportReason, "reports_reason_chk"),
            in_choices("status", ReportStatus, "reports_status_chk"),
            models.CheckConstraint(condition=~Q(reporter=F("reported_user")) | Q(reported_user__isnull=True),
                                   name="reports_self_chk"),
            models.CheckConstraint(
                condition=Q(status__in=["resolved", "dismissed"], resolved_at__isnull=False)
                | (~Q(status__in=["resolved", "dismissed"]) & Q(resolved_at__isnull=True)),
                name="reports_resolved_chk"),
        ]
