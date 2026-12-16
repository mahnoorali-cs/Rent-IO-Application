"""Home / Filters / Sort query parameters for GET /properties/ and /properties/count/."""
from decimal import Decimal

from django.db.models import Q
from django_filters import rest_framework as filters

from common.models import SQFT_PER_UNIT, SizeUnit

from .models import Furnishing, HostelFor, PropertyCategory, RoomType


class CharInFilter(filters.BaseInFilter, filters.CharFilter):
    """?type=house,flat"""


class NumberInFilter(filters.BaseInFilter, filters.NumberFilter):
    """?area=1,2"""


SORTS = {
    "newest": ("-approved_at", "-id"),
    "oldest": ("approved_at", "id"),
    "price_asc": ("monthly_rent", "-id"),
    "price_desc": ("-monthly_rent", "-id"),
    "size_asc": ("size_sqft", "-id"),
    "size_desc": ("-size_sqft", "-id"),
}


class PropertyFilter(filters.FilterSet):
    category = filters.ChoiceFilter(field_name="property_type__category", choices=PropertyCategory.choices)
    type = CharInFilter(field_name="property_type_id", help_text="Comma-separated: house,flat")
    city = filters.NumberFilter(field_name="area__city_id")
    area = NumberInFilter(field_name="area_id", help_text="Comma-separated area ids")
    society = filters.NumberFilter(field_name="society_id")
    city_name = filters.CharFilter(field_name="area__city__name", lookup_expr="iexact", max_length=60)
    area_name = filters.CharFilter(field_name="area__name", lookup_expr="icontains", max_length=60,
                                   help_text="Typed area name (mobile filter box)")
    society_name = filters.CharFilter(field_name="society__name", lookup_expr="icontains", max_length=60)
    q = filters.CharFilter(method="search", max_length=100, help_text="Area, society or city name")

    size_min = filters.NumberFilter(method="noop", min_value=0)
    size_max = filters.NumberFilter(method="noop", min_value=0)
    size_unit = filters.ChoiceFilter(method="noop", choices=SizeUnit.choices, help_text="Unit of size_min/max (default marla)")
    rent_min = filters.NumberFilter(field_name="monthly_rent", lookup_expr="gte", min_value=0)
    rent_max = filters.NumberFilter(field_name="monthly_rent", lookup_expr="lte", min_value=0)

    portions = filters.NumberFilter(field_name="total_portions")
    storeys = filters.NumberFilter(field_name="total_storeys")
    bedrooms = filters.NumberFilter(field_name="bedrooms", help_text="Exactly this many")
    bedrooms_min = filters.NumberFilter(field_name="bedrooms", lookup_expr="gte", help_text="This many or more (4+)")
    bathrooms = filters.NumberFilter(field_name="bathrooms")
    bathrooms_min = filters.NumberFilter(field_name="bathrooms", lookup_expr="gte")
    furnishing = filters.MultipleChoiceFilter(choices=Furnishing.choices)
    parking = filters.ChoiceFilter(method="filter_parking", choices=[("required", "Required")])
    room_type = filters.ChoiceFilter(choices=RoomType.choices)
    hostel_for = filters.ChoiceFilter(choices=HostelFor.choices)
    floor_level = filters.NumberFilter()

    sort = filters.ChoiceFilter(method="apply_sort", choices=[(k, k) for k in SORTS],
                                help_text="Boosted listings stay first within any sort")

    def noop(self, queryset, name, value):
        return queryset  # handled together in filter_queryset

    def search(self, queryset, name, value):
        value = value.strip()
        return queryset.filter(Q(area__name__icontains=value) | Q(society__name__icontains=value)
                               | Q(area__city__name__icontains=value)) if value else queryset

    def filter_parking(self, queryset, name, value):
        return queryset.filter(has_parking=True)

    def apply_sort(self, queryset, name, value):
        return queryset.order_by("-is_boosted", *SORTS[value])

    def filter_queryset(self, queryset):
        queryset = super().filter_queryset(queryset)
        data = self.form.cleaned_data
        factor = Decimal(str(SQFT_PER_UNIT[data.get("size_unit") or SizeUnit.MARLA]))
        if data.get("size_min") is not None:
            queryset = queryset.filter(size_sqft__gte=data["size_min"] * factor)
        if data.get("size_max") is not None:
            queryset = queryset.filter(size_sqft__lte=data["size_max"] * factor)
        return queryset
