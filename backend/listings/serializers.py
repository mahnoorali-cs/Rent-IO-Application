from datetime import timedelta
from decimal import Decimal

from django.utils import timezone
from rest_framework import serializers

from common.images import validate_picture

from .models import (Area, City, MediaType, Property, PropertyMedia, PropertyStatus, PropertyType, Report,
                     ReportReason, Society)

NEW_FOR = timedelta(hours=72)
PHOTO_MAX_BYTES = 10 * 1024 * 1024
UNIT_LABELS = {"marla": "Marla", "kanal": "Kanal", "sqft": "sq ft", "sqyd": "sq yd", "sqm": "sq m"}


def floor_label(level: int | None) -> str:
    if level is None:
        return ""
    names = {-1: "basement", 0: "ground floor", 1: "first floor", 2: "second floor", 3: "third floor"}
    if level in names:
        return names[level]
    if level < -1:
        return f"basement {-level}"
    suffix = "th" if 10 <= level % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(level % 10, "th")
    return f"{level}{suffix} floor"


def listing_title(p: Property) -> str:
    """'5 Marla house · lower portion', 'Single room, boys hostel', '2 bed flat', 'Shop · ground floor'."""
    size = f"{Decimal(str(p.size_value)).normalize():f} {UNIT_LABELS[p.size_unit]}" if p.size_value and p.size_unit else ""
    if p.property_type_id == "house":
        scope = f" · {p.portion_position} portion" if p.rent_scope == "portion" else " (whole)"
        return f"{size} house{scope}".strip()
    if p.property_type_id == "hostel_room":
        room = f"{(p.room_type or 'single').capitalize()} room"
        return f"{room}, {p.hostel_for} hostel" if p.hostel_for else room
    if p.property_type_id == "flat":
        return f"{p.bedrooms} bed flat" if p.bedrooms else "Flat"
    if p.property_type_id == "shop":
        return f"Shop · {floor_label(p.floor_level)}" if p.floor_level is not None else "Shop"
    return str(p.property_type)


def absolute(request, url: str | None) -> str | None:
    return request.build_absolute_uri(url) if (request and url) else url


# ---------------------------------------------------------------- locations and types

class CitySerializer(serializers.ModelSerializer):
    class Meta:
        model = City
        fields = ["id", "name"]


class AreaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Area
        fields = ["id", "name", "city_id"]


class SocietySerializer(serializers.ModelSerializer):
    class Meta:
        model = Society
        fields = ["id", "name", "area_id"]


class LocationResultSerializer(serializers.Serializer):
    type = serializers.ChoiceField(choices=["city", "area", "society"])
    id = serializers.IntegerField()
    name = serializers.CharField()
    label = serializers.CharField(help_text="What to show, e.g. 'Johar Town, Lahore'")


class PropertyTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = PropertyType
        fields = ["code", "name", "category"]


class MediaSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()

    class Meta:
        model = PropertyMedia
        fields = ["id", "media_type", "url", "sort_order", "duration_seconds"]

    def get_url(self, media) -> str:
        return absolute(self.context.get("request"), media.file.url)


# ---------------------------------------------------------------- cards (Home, Favourites, My properties)

class MatchSerializer(serializers.Serializer):
    type = serializers.ChoiceField(choices=["exact", "partial"])
    mismatches = serializers.ListField(child=serializers.DictField())


class PropertyCardSerializer(serializers.ModelSerializer):
    """Needs the annotations from listings.queries.with_card_data."""

    property_type = serializers.CharField(source="property_type_id")
    title = serializers.SerializerMethodField()
    city = serializers.CharField(source="area.city.name", default=None)
    area = serializers.CharField(source="area.name", default=None)
    society = serializers.CharField(source="society.name", default=None)
    cover_photo_url = serializers.SerializerMethodField()
    photo_count = serializers.IntegerField()
    has_video = serializers.BooleanField()
    is_favourite = serializers.BooleanField()
    badges = serializers.SerializerMethodField()
    match = serializers.SerializerMethodField()

    class Meta:
        model = Property
        fields = ["public_id", "property_type", "title", "status", "monthly_rent", "city", "area", "society",
                  "size_value", "size_unit", "size_sqft", "bedrooms", "bathrooms", "total_portions",
                  "portion_position", "floor_level", "room_type", "hostel_for", "meals_included", "has_attached_bath",
                  "cover_photo_url", "photo_count", "has_video", "badges", "is_favourite", "match"]

    def get_title(self, p) -> str:
        return listing_title(p)

    def get_cover_photo_url(self, p) -> str | None:
        if not p.cover_photo:
            return None
        return absolute(self.context.get("request"), PropertyMedia._meta.get_field("file").storage.url(p.cover_photo))

    def get_badges(self, p) -> list[str]:
        badges = []
        if p.match_type:
            badges.append(f"{p.match_type}_match")
        if p.is_boosted:
            badges.append("boosted")
        if p.approved_at and timezone.now() - p.approved_at < NEW_FOR:
            badges.append("new")
        return badges

    def get_match(self, p) -> dict | None:
        return {"type": p.match_type, "mismatches": p.match_mismatches or []} if p.match_type else None


class PropertyDetailSerializer(PropertyCardSerializer):
    """Public detail. The phone number is never here; use reveal-phone."""

    media = MediaSerializer(many=True, read_only=True)
    landlord = serializers.SerializerMethodField()

    class Meta(PropertyCardSerializer.Meta):
        fields = PropertyCardSerializer.Meta.fields + [
            "description", "rent_scope", "total_storeys", "furnishing", "has_parking", "address_line",
            "approved_at", "media", "landlord"]

    def get_landlord(self, p) -> dict:
        name = p.owner.full_name
        initials = "".join(part[0] for part in name.split()[:2]).upper()
        return {"public_id": p.owner.public_id, "full_name": name, "initials": initials, "phone_visible": p.show_phone}


class FavouriteCardSerializer(PropertyCardSerializer):
    saved_at = serializers.DateTimeField()

    class Meta(PropertyCardSerializer.Meta):
        fields = PropertyCardSerializer.Meta.fields + ["saved_at"]


# ---------------------------------------------------------------- owner side

ACTIONS = {
    PropertyStatus.DRAFT: ["continue", "delete"],
    PropertyStatus.PENDING_PAYMENT: ["continue", "delete"],
    PropertyStatus.PENDING_REVIEW: ["edit"],
    PropertyStatus.APPROVED: ["boost", "visits", "mark_rented", "edit", "hide"],
    PropertyStatus.HIDDEN: ["show_again"],
    PropertyStatus.REJECTED: ["edit_and_resubmit"],
    PropertyStatus.RENTED: ["rent_record"],
}


class MyPropertySerializer(PropertyCardSerializer):
    """My properties list. Needs listings.queries.owner_listings."""

    rejection_reason = serializers.CharField(read_only=True)
    boost = serializers.SerializerMethodField()
    open_visit_requests = serializers.IntegerField()
    tenancy = serializers.SerializerMethodField()
    actions = serializers.SerializerMethodField()

    class Meta(PropertyCardSerializer.Meta):
        fields = PropertyCardSerializer.Meta.fields + [
            "rejection_reason", "is_free_listing", "boost", "open_visit_requests", "tenancy", "actions",
            "created_at", "updated_at"]

    def get_boost(self, p) -> dict:
        return {"active": p.is_boosted, "ends_at": p.boosted_until if p.is_boosted else None}

    def get_tenancy(self, p) -> dict | None:
        return {"id": p.tenancy_id, "tenant_name": p.tenant_name} if p.tenancy_id else None

    def get_actions(self, p) -> list[str]:
        return ACTIONS.get(p.status, [])


class PropertyWriteSerializer(serializers.ModelSerializer):
    """Post property steps 1-3 and Edit. Only these fields can ever be set by the owner."""

    property_type = serializers.SlugRelatedField(slug_field="code", queryset=PropertyType.objects.filter(is_active=True))
    area_id = serializers.PrimaryKeyRelatedField(source="area", queryset=Area.objects.filter(city__is_active=True),
                                                 required=False, allow_null=True)
    society_id = serializers.PrimaryKeyRelatedField(source="society", queryset=Society.objects.all(),
                                                    required=False, allow_null=True)
    size_value = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"), required=False)
    monthly_rent = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("1"), max_value=Decimal("100000000"),
                                            required=False)
    total_portions = serializers.IntegerField(min_value=1, max_value=10, required=False, allow_null=True)
    total_storeys = serializers.IntegerField(min_value=1, max_value=20, required=False, allow_null=True)
    floor_level = serializers.IntegerField(min_value=-3, max_value=150, required=False, allow_null=True)
    bedrooms = serializers.IntegerField(min_value=0, max_value=30, required=False, allow_null=True)
    bathrooms = serializers.IntegerField(min_value=0, max_value=30, required=False, allow_null=True)
    description = serializers.CharField(max_length=5000, required=False, allow_blank=True)

    class Meta:
        model = Property
        fields = ["property_type", "rent_scope", "total_portions", "total_storeys", "portion_position", "room_type",
                  "hostel_for", "has_attached_bath", "meals_included", "floor_level", "area_id", "society_id",
                  "address_line", "size_value", "size_unit", "bedrooms", "bathrooms", "furnishing", "has_parking",
                  "description", "monthly_rent", "show_phone"]


class MyPropertyDetailSerializer(PropertyDetailSerializer):
    """Owner's view of one listing: everything, including drafts and the rejection reason."""

    area_id = serializers.IntegerField(read_only=True)
    society_id = serializers.IntegerField(read_only=True)

    class Meta(PropertyDetailSerializer.Meta):
        fields = PropertyDetailSerializer.Meta.fields + [
            "area_id", "society_id", "show_phone", "rejection_reason", "is_free_listing", "submitted_at",
            "created_at", "updated_at"]


class MediaUploadSerializer(serializers.Serializer):
    media_type = serializers.ChoiceField(choices=MediaType.choices)
    file = serializers.FileField(help_text="Photo: JPEG/PNG/WebP up to 10 MB. Video: MP4/MOV up to 100 MB.")

    def validate(self, attrs):
        if attrs["media_type"] == MediaType.PHOTO:
            try:
                validate_picture(attrs["file"], max_bytes=PHOTO_MAX_BYTES)
            except serializers.ValidationError as exc:
                raise serializers.ValidationError({"file": exc.detail})
        return attrs


class AvailabilitySerializer(serializers.Serializer):
    available = serializers.BooleanField(help_text="false = hide from search, true = show again")


class MediaOrderSerializer(serializers.Serializer):
    sort_order = serializers.IntegerField(min_value=0, max_value=9, help_text="0 = cover photo")


# ---------------------------------------------------------------- reports

class ReportCreateSerializer(serializers.ModelSerializer):
    property_id = serializers.SlugRelatedField(
        source="property", slug_field="public_id", required=False, allow_null=True,
        queryset=Property.objects.exclude(status__in=[PropertyStatus.DRAFT, PropertyStatus.ARCHIVED]))
    reported_user_id = serializers.UUIDField(required=False, allow_null=True)
    reason = serializers.ChoiceField(choices=ReportReason.choices)
    details = serializers.CharField(max_length=2000, required=False, allow_blank=True, default="")

    class Meta:
        model = Report
        fields = ["id", "reason", "details", "property_id", "reported_user_id", "status", "created_at"]
        read_only_fields = ["id", "status", "created_at"]
