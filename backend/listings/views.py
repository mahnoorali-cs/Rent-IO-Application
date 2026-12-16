from django.db.models import Case, IntegerField, Q, Value, When
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import generics, serializers, status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from common.pagination import PagePagination

from . import queries, services
from .filters import PropertyFilter
from .models import Area, City, PropertyMedia, PropertyStatus, PropertyType, Society
from .serializers import (
    AreaSerializer, AvailabilitySerializer, CitySerializer, FavouriteCardSerializer, LocationResultSerializer, MediaOrderSerializer,
    MediaSerializer, MediaUploadSerializer, MyPropertyDetailSerializer, MyPropertySerializer, PropertyCardSerializer,
    PropertyDetailSerializer, PropertyTypeSerializer, PropertyWriteSerializer, ReportCreateSerializer,
    SocietySerializer,
)

LOOKUP = "public_id"


# ================================================================ locations and types (public)

class LocationSearchView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(tags=["Locations"], responses=LocationResultSerializer(many=True),
                   parameters=[OpenApiParameter("q", str, required=True, description="At least 2 letters")],
                   summary="Search box: cities, areas and societies")
    def get(self, request):
        q = request.query_params.get("q", "").strip()[:60]
        if len(q) < 2:
            raise ValidationError({"q": ["Type at least 2 letters."]})
        starts_first = Case(When(name__istartswith=q, then=Value(0)), default=Value(1), output_field=IntegerField())
        cities = City.objects.filter(is_active=True, name__icontains=q).annotate(r=starts_first).order_by("r", "name")[:5]
        areas = (Area.objects.filter(city__is_active=True, name__icontains=q).select_related("city")
                 .annotate(r=starts_first).order_by("r", "name")[:10])
        societies = (Society.objects.filter(area__city__is_active=True, name__icontains=q)
                     .select_related("area__city").annotate(r=starts_first).order_by("r", "name")[:10])
        results = (
            [{"type": "city", "id": c.id, "name": c.name, "label": c.name} for c in cities]
            + [{"type": "area", "id": a.id, "name": a.name, "label": f"{a.name}, {a.city.name}"} for a in areas]
            + [{"type": "society", "id": s.id, "name": s.name, "label": f"{s.name}, {s.area.name}"} for s in societies]
        )
        return Response(results)


@extend_schema(tags=["Locations"], summary="Cities")
class CityListView(generics.ListAPIView):
    permission_classes = [AllowAny]
    pagination_class = None
    serializer_class = CitySerializer
    queryset = City.objects.filter(is_active=True)


@extend_schema(tags=["Locations"], summary="Areas in a city",
               parameters=[OpenApiParameter("q", str, description="Filter by name")])
class CityAreaListView(generics.ListAPIView):
    permission_classes = [AllowAny]
    pagination_class = None
    serializer_class = AreaSerializer
    queryset = Area.objects.none()  # for the API docs; get_queryset is what runs

    def get_queryset(self):
        city = get_object_or_404(City, pk=self.kwargs["pk"], is_active=True)
        qs = city.areas.all()
        if q := self.request.query_params.get("q", "").strip()[:60]:
            qs = qs.filter(name__icontains=q)
        return qs


@extend_schema(tags=["Locations"], summary="Societies in an area")
class AreaSocietyListView(generics.ListAPIView):
    permission_classes = [AllowAny]
    pagination_class = None
    serializer_class = SocietySerializer
    queryset = Society.objects.none()

    def get_queryset(self):
        return get_object_or_404(Area, pk=self.kwargs["pk"]).societies.all()


@extend_schema(tags=["Listings"], summary="Property types (Residential / Commercial chips)")
class PropertyTypeListView(generics.ListAPIView):
    permission_classes = [AllowAny]
    pagination_class = None
    serializer_class = PropertyTypeSerializer
    queryset = PropertyType.objects.filter(is_active=True)


# ================================================================ browsing (public)

@extend_schema(tags=["Listings"], summary="Home feed, filters and sort (boosted first)")
class PropertyListView(generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = PropertyCardSerializer
    pagination_class = PagePagination
    filterset_class = PropertyFilter

    def get_queryset(self):
        return queries.public_listings(self.request.user)


@extend_schema(tags=["Listings"], summary='Filters: the "Show 24 results" number',
               responses=inline_serializer("PropertyCount", {"count": serializers.IntegerField()}))
class PropertyCountView(generics.ListAPIView):
    """Same filters as /properties/, answers only the count."""

    permission_classes = [AllowAny]
    filterset_class = PropertyFilter
    pagination_class = None

    def get_queryset(self):
        return queries.public_listings(None)

    def list(self, request, *args, **kwargs):
        return Response({"count": self.filter_queryset(self.get_queryset()).order_by().count()})


@extend_schema(tags=["Listings"], summary="Suggested for you (matches your active requirements)")
class SuggestedListView(generics.ListAPIView):
    queryset = queries.Property.objects.none()  # for the API docs; get_queryset is what runs
    serializer_class = PropertyCardSerializer
    pagination_class = None

    def get_queryset(self):
        return queries.suggested_listings(self.request.user)


@extend_schema(tags=["Listings"], summary="Property details")
class PropertyDetailView(generics.RetrieveAPIView):
    permission_classes = [AllowAny]
    serializer_class = PropertyDetailSerializer
    lookup_field = LOOKUP

    def get_queryset(self):
        return queries.visible_detail(self.request.user).select_related("owner").prefetch_related("media")


class RevealPhoneView(APIView):
    throttle_scope = "reveal_phone"

    @extend_schema(tags=["Listings"], request=None,
                   responses=inline_serializer("RevealedPhone", {"phone": serializers.CharField()}),
                   summary="Show number (then the app opens the dialler)")
    def post(self, request, public_id):
        prop = get_object_or_404(queries.visible_detail(request.user).select_related("owner"), public_id=public_id)
        return Response({"phone": services.reveal_phone(prop)})


# ================================================================ favourites

@extend_schema(tags=["Favourites"], summary="Saved listings, newest saved first")
class FavouriteListView(generics.ListAPIView):
    queryset = queries.Property.objects.none()  # for the API docs; get_queryset is what runs
    serializer_class = FavouriteCardSerializer
    pagination_class = PagePagination

    def get_queryset(self):
        return queries.favourite_listings(self.request.user)


class FavouriteView(APIView):
    @extend_schema(tags=["Favourites"], request=None, responses={204: None}, summary="Save (heart)")
    def put(self, request, public_id):
        prop = get_object_or_404(queries.public_listings(None), public_id=public_id)
        services.add_favourite(request.user, prop)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(tags=["Favourites"], responses={204: None}, summary="Unsave")
    def delete(self, request, public_id):
        services.remove_favourite(request.user, get_object_or_404(queries.Property, public_id=public_id))
        return Response(status=status.HTTP_204_NO_CONTENT)


# ================================================================ my properties (owner only)

class MyPropertyListCreateView(generics.ListCreateAPIView):
    queryset = queries.Property.objects.none()  # for the API docs; get_queryset is what runs
    pagination_class = PagePagination

    def get_queryset(self):
        return queries.owner_listings(self.request.user)

    def get_serializer_class(self):
        return PropertyWriteSerializer if self.request.method == "POST" else MyPropertySerializer

    @extend_schema(tags=["My properties"], summary="Listed by me")
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(tags=["My properties"], request=PropertyWriteSerializer, responses={201: MyPropertyDetailSerializer},
                   summary="Post property step 1: create a draft")
    def post(self, request, *args, **kwargs):
        data = PropertyWriteSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        if "property_type" not in data.validated_data:
            raise ValidationError({"property_type": ["This field is required."]})
        prop = services.create_draft(request.user, data.validated_data)
        return Response(self._detail(prop), status=status.HTTP_201_CREATED)

    def _detail(self, prop):
        obj = queries.visible_detail(self.request.user).prefetch_related("media").get(pk=prop.pk)
        return MyPropertyDetailSerializer(obj, context=self.get_serializer_context()).data


class MyPropertyDetailView(APIView):
    def get_object(self, public_id):
        qs = queries.with_card_data(queries.Property.objects.filter(owner=self.request.user), self.request.user)
        return get_object_or_404(qs.exclude(status=PropertyStatus.ARCHIVED).select_related("owner")
                                 .prefetch_related("media"), public_id=public_id)

    def respond(self, prop, code=status.HTTP_200_OK):
        prop = self.get_object(prop.public_id)
        return Response(MyPropertyDetailSerializer(prop, context={"request": self.request}).data, status=code)

    @extend_schema(tags=["My properties"], responses=MyPropertyDetailSerializer, summary="Open one of my listings")
    def get(self, request, public_id):
        return self.respond(self.get_object(public_id))

    @extend_schema(tags=["My properties"], request=PropertyWriteSerializer, responses=MyPropertyDetailSerializer,
                   summary="Post property steps 2-3, Edit, Edit and resubmit")
    def patch(self, request, public_id):
        prop = self.get_object(public_id)
        data = PropertyWriteSerializer(prop, data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        return self.respond(services.update_listing(prop, data.validated_data))

    @extend_schema(tags=["My properties"], responses={204: None}, summary="Delete a draft, archive the rest")
    def delete(self, request, public_id):
        services.delete_listing(self.get_object(public_id))
        return Response(status=status.HTTP_204_NO_CONTENT)


class MyPropertyAvailabilityView(APIView):
    @extend_schema(tags=["My properties"], request=AvailabilitySerializer, responses=MyPropertyDetailSerializer,
                   summary="Hide from search / Show in search again")
    def post(self, request, public_id):
        prop = get_object_or_404(queries.Property.objects.filter(owner=request.user), public_id=public_id)
        data = AvailabilitySerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.set_availability(prop, data.validated_data["available"])
        return MyPropertyDetailView(request=request).respond(prop)


class MyPropertyMediaView(APIView):
    throttle_scope = "uploads"

    @extend_schema(tags=["My properties"], request={"multipart/form-data": MediaUploadSerializer},
                   responses={201: MediaSerializer}, summary="Add a photo or the video")
    def post(self, request, public_id):
        prop = get_object_or_404(queries.Property.objects.filter(owner=request.user), public_id=public_id)
        data = MediaUploadSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        media = services.add_media(prop, data.validated_data["file"], data.validated_data["media_type"])
        return Response(MediaSerializer(media, context={"request": request}).data, status=status.HTTP_201_CREATED)


class MyPropertyMediaDetailView(APIView):
    def get_objects(self, public_id, media_id):
        media = get_object_or_404(PropertyMedia.objects.select_related("property"),
                                  pk=media_id, property__public_id=public_id, property__owner=self.request.user)
        return media.property, media

    @extend_schema(tags=["My properties"], request=MediaOrderSerializer, responses=MediaSerializer,
                   summary="Move a photo (0 = cover)")
    def patch(self, request, public_id, media_id):
        prop, media = self.get_objects(public_id, media_id)
        data = MediaOrderSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        media = services.move_photo(prop, media, data.validated_data["sort_order"])
        return Response(MediaSerializer(media, context={"request": request}).data)

    @extend_schema(tags=["My properties"], responses={204: None}, summary="Remove a photo or the video")
    def delete(self, request, public_id, media_id):
        services.delete_media(*self.get_objects(public_id, media_id))
        return Response(status=status.HTTP_204_NO_CONTENT)


# ================================================================ reports

class ReportCreateView(APIView):
    throttle_scope = "reports"

    @extend_schema(tags=["Reports"], request=ReportCreateSerializer, responses={201: ReportCreateSerializer},
                   summary="Report a problem / Report this listing")
    def post(self, request):
        data = ReportCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        reported_user = None
        if user_id := data.validated_data.pop("reported_user_id", None):
            reported_user = get_object_or_404(User, public_id=user_id, deleted_at__isnull=True)
        report = services.create_report(request.user, prop=data.validated_data.get("property"),
                                        reported_user=reported_user, reason=data.validated_data["reason"],
                                        details=data.validated_data.get("details", ""))
        return Response(ReportCreateSerializer(report).data, status=status.HTTP_201_CREATED)
