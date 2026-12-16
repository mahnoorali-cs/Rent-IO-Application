from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from common.pagination import PagePagination
from listings import queries
from listings.models import Area, Property, PropertyStatus
from listings.serializers import PropertyCardSerializer

from . import services
from .models import Requirement
from .serializers import RequirementSerializer, RequirementWriteSerializer


def my_requirements(user):
    live = Q(matches__property__status=PropertyStatus.APPROVED)
    return (Requirement.objects.filter(user=user).select_related("property_type")
            .prefetch_related(Prefetch("areas", queryset=Area.objects.order_by("name")))
            .annotate(exact_count=Count("matches", filter=live & Q(matches__match_type="exact")),
                      partial_count=Count("matches", filter=live & Q(matches__match_type="partial")))
            .order_by("-created_at"))


class RequirementListCreateView(APIView):
    @extend_schema(tags=["Requirements"], responses=RequirementSerializer(many=True), summary="My requirements")
    def get(self, request):
        return Response(RequirementSerializer(my_requirements(request.user), many=True).data)

    @extend_schema(tags=["Requirements"], request=RequirementWriteSerializer, responses={201: RequirementSerializer},
                   summary="New requirement (matches show at once)")
    def post(self, request):
        data = RequirementWriteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        req = services.create_requirement(request.user, dict(data.validated_data))
        return Response(RequirementSerializer(my_requirements(request.user).get(pk=req.pk)).data,
                        status=status.HTTP_201_CREATED)


class RequirementDetailView(APIView):
    def get_object(self, request, pk) -> Requirement:
        return get_object_or_404(my_requirements(request.user), pk=pk)

    def respond(self, request, pk):
        return Response(RequirementSerializer(self.get_object(request, pk)).data)

    @extend_schema(tags=["Requirements"], responses=RequirementSerializer, summary="Open one (for editing)")
    def get(self, request, pk):
        return self.respond(request, pk)

    @extend_schema(tags=["Requirements"], request=RequirementWriteSerializer, responses=RequirementSerializer,
                   summary="Edit, or Active / Paused toggle")
    def patch(self, request, pk):
        req = self.get_object(request, pk)
        data = RequirementWriteSerializer(req, data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        services.update_requirement(req, dict(data.validated_data))
        return self.respond(request, pk)

    @extend_schema(tags=["Requirements"], responses={204: None}, summary="Delete")
    def delete(self, request, pk):
        self.get_object(request, pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["Requirements"], summary='"1 exact · 1 partial match →": the matching listings, exact first')
class RequirementMatchesView(generics.ListAPIView):
    serializer_class = PropertyCardSerializer
    pagination_class = PagePagination
    queryset = Property.objects.none()

    def get_queryset(self):
        req = get_object_or_404(Requirement, pk=self.kwargs["pk"], user=self.request.user)
        qs = Property.objects.filter(status=PropertyStatus.APPROVED, requirement_matches__requirement=req)
        return queries.with_card_data(qs, self.request.user, requirement=req).order_by("match_type", "-approved_at")
