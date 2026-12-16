from decimal import Decimal

from rest_framework import serializers

from common.models import SizeUnit
from listings.models import Area, PropertyType

from .models import Requirement, RequirementStatus

MAX_AREAS = 10


class RequirementSerializer(serializers.ModelSerializer):
    """My requirements card. Needs the exact_count / partial_count annotations."""

    property_type = serializers.CharField(source="property_type_id")
    property_type_name = serializers.CharField(source="property_type.name")
    areas = serializers.SerializerMethodField()
    title = serializers.SerializerMethodField()
    match_counts = serializers.SerializerMethodField()

    class Meta:
        model = Requirement
        fields = ["id", "title", "property_type", "property_type_name", "areas", "size_min", "size_max", "size_unit",
                  "portions", "bedrooms", "bathrooms", "floor_level", "budget_min", "budget_max", "other_preferences",
                  "status", "match_counts", "created_at", "updated_at"]

    def get_areas(self, req) -> list[dict]:
        return [{"id": a.id, "name": a.name} for a in req.areas.all()]

    def get_title(self, req) -> str:
        """'House, Johar Town, Wapda Town' / 'Shop, anywhere'."""
        names = ", ".join(a.name for a in req.areas.all()) or "anywhere"
        return f"{req.property_type.name}, {names}"

    def get_match_counts(self, req) -> dict:
        return {"exact": getattr(req, "exact_count", 0), "partial": getattr(req, "partial_count", 0)}


class RequirementWriteSerializer(serializers.ModelSerializer):
    """New requirement / edit. "Any" in a picker is sent as null."""

    property_type = serializers.SlugRelatedField(slug_field="code", queryset=PropertyType.objects.filter(is_active=True))
    area_ids = serializers.PrimaryKeyRelatedField(source="areas", many=True, required=False,
                                                  queryset=Area.objects.filter(city__is_active=True),
                                                  help_text="Up to 10 areas; empty = anywhere")
    size_min = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"), required=False,
                                        allow_null=True)
    size_max = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"), required=False,
                                        allow_null=True)
    size_unit = serializers.ChoiceField(choices=SizeUnit.choices, required=False)
    portions = serializers.IntegerField(min_value=1, max_value=10, required=False, allow_null=True)
    bedrooms = serializers.IntegerField(min_value=1, max_value=30, required=False, allow_null=True,
                                        help_text="4 means 4+")
    bathrooms = serializers.IntegerField(min_value=1, max_value=30, required=False, allow_null=True,
                                         help_text="3 means 3+")
    floor_level = serializers.IntegerField(min_value=-3, max_value=150, required=False, allow_null=True)
    budget_min = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"), required=False,
                                          allow_null=True)
    budget_max = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("1"), required=False,
                                          allow_null=True)
    other_preferences = serializers.CharField(max_length=255, required=False, allow_blank=True)
    status = serializers.ChoiceField(choices=RequirementStatus.choices, required=False)

    class Meta:
        model = Requirement
        fields = ["property_type", "area_ids", "size_min", "size_max", "size_unit", "portions", "bedrooms",
                  "bathrooms", "floor_level", "budget_min", "budget_max", "other_preferences", "status"]

    def validate_area_ids(self, areas):
        if len(areas) > MAX_AREAS:
            raise serializers.ValidationError(f"Choose up to {MAX_AREAS} areas.")
        return areas
