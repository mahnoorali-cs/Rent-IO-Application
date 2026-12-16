import mimetypes
import os

from django.db.models import Prefetch, Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from listings.models import Property, PropertyStatus

from . import services
from .models import RentInstallment, RentPayment, Tenancy, VisitRequest
from .serializers import (CandidateSerializer, RentPaymentCreateSerializer, RentPaymentSerializer,
                          TenancyCreateSerializer, TenancyDetailSerializer, TenancyEndSerializer,
                          TenancyListSerializer, VisitCreateSerializer, VisitScheduleSerializer, VisitSerializer)

VISIT_RELATED = ("property__area", "requester")


def owned_property(request, public_id) -> Property:
    return get_object_or_404(Property.objects.filter(owner=request.user), public_id=public_id)


def tenancy_detail_queryset():
    installments = RentInstallment.objects.prefetch_related("payments")
    return (Tenancy.objects.select_related("property__area", "landlord", "tenant")
            .prefetch_related(Prefetch("installments", queryset=installments)))


# ================================================================ visits

class VisitRequestCreateView(APIView):
    @extend_schema(tags=["Visits"], request=VisitCreateSerializer, responses={201: VisitSerializer},
                   summary="Request visit")
    def post(self, request, public_id):
        prop = get_object_or_404(Property.objects.filter(status=PropertyStatus.APPROVED), public_id=public_id)
        data = VisitCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        visit = services.request_visit(request.user, prop, **data.validated_data)
        return Response(VisitSerializer(visit).data, status=status.HTTP_201_CREATED)


@extend_schema(tags=["Visits"], summary="My visit requests (as the visitor)")
class MyVisitRequestListView(generics.ListAPIView):
    serializer_class = VisitSerializer
    queryset = VisitRequest.objects.none()

    def get_queryset(self):
        return VisitRequest.objects.filter(requester=self.request.user).select_related(*VISIT_RELATED)


@extend_schema(tags=["Visits"], summary='Visit requests on my listing ("Visits (2)")',
               parameters=[OpenApiParameter("status", str, description="Comma-separated, e.g. requested,scheduled")])
class PropertyVisitRequestListView(generics.ListAPIView):
    serializer_class = VisitSerializer
    queryset = VisitRequest.objects.none()

    def get_queryset(self):
        qs = owned_property(self.request, self.kwargs["public_id"]).visit_requests.select_related(*VISIT_RELATED)
        if statuses := self.request.query_params.get("status"):
            qs = qs.filter(status__in=[s.strip() for s in statuses.split(",")])
        return qs


class _VisitAction(APIView):
    def owner_visit(self, request, pk) -> VisitRequest:
        return get_object_or_404(VisitRequest.objects.select_related(*VISIT_RELATED), pk=pk,
                                 property__owner=request.user)


class VisitScheduleView(_VisitAction):
    @extend_schema(tags=["Visits"], request=VisitScheduleSerializer, responses=VisitSerializer,
                   summary="Set visit (date and time); also to change the time")
    def post(self, request, pk):
        data = VisitScheduleSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        visit = services.schedule_visit(self.owner_visit(request, pk), when=data.validated_data["scheduled_at"])
        return Response(VisitSerializer(visit).data)


class VisitDeclineView(_VisitAction):
    @extend_schema(tags=["Visits"], request=None, responses=VisitSerializer, summary="Decline")
    def post(self, request, pk):
        return Response(VisitSerializer(services.decline_visit(self.owner_visit(request, pk))).data)


class VisitCancelView(APIView):
    @extend_schema(tags=["Visits"], request=None, responses=VisitSerializer, summary="Cancel visit (landlord or visitor)")
    def post(self, request, pk):
        visit = get_object_or_404(VisitRequest.objects.select_related(*VISIT_RELATED),
                                  Q(property__owner=request.user) | Q(requester=request.user), pk=pk)
        return Response(VisitSerializer(services.cancel_visit(visit, request.user)).data)


# ================================================================ tenancies

class TenantCandidatesView(APIView):
    @extend_schema(tags=["Tenancies"], responses=CandidateSerializer(many=True),
                   summary="Mark as rented: people who asked to visit")
    def get(self, request, public_id):
        visits = services.tenant_candidates(owned_property(request, public_id))
        return Response(CandidateSerializer(visits, many=True).data)


class TenancyCreateView(APIView):
    @extend_schema(tags=["Tenancies"], request=TenancyCreateSerializer, responses={201: TenancyDetailSerializer},
                   summary="Mark as rented: start the tenancy and its rent record")
    def post(self, request, public_id):
        prop = owned_property(request, public_id)
        data = TenancyCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        visit = get_object_or_404(VisitRequest, pk=data.validated_data.pop("visit_request_id"), property=prop)
        data.validated_data.setdefault("monthly_rent", prop.monthly_rent)
        tenancy = services.start_tenancy(prop, visit=visit, **data.validated_data)
        tenancy = tenancy_detail_queryset().get(pk=tenancy.pk)
        return Response(TenancyDetailSerializer(tenancy, context={"request": request}).data,
                        status=status.HTTP_201_CREATED)


@extend_schema(tags=["Tenancies"], summary="Rented by me (role=tenant) or my tenants (role=landlord)",
               parameters=[OpenApiParameter("role", str, enum=["tenant", "landlord"], default="tenant")])
class MyTenancyListView(generics.ListAPIView):
    serializer_class = TenancyListSerializer
    queryset = Tenancy.objects.none()

    def get_queryset(self):
        side = "landlord" if self.request.query_params.get("role") == "landlord" else "tenant"
        return (Tenancy.objects.filter(**{side: self.request.user})
                .select_related("property__area", "landlord", "tenant"))


@extend_schema(tags=["Tenancies"], summary="Rent record (landlord or tenant)")
class TenancyDetailView(generics.RetrieveAPIView):
    serializer_class = TenancyDetailSerializer
    queryset = Tenancy.objects.none()

    def get_queryset(self):
        user = self.request.user
        return tenancy_detail_queryset().filter(Q(landlord=user) | Q(tenant=user))


class TenancyEndView(APIView):
    @extend_schema(tags=["Tenancies"], request=TenancyEndSerializer, responses=TenancyListSerializer,
                   summary="End the tenancy early; the listing goes live again")
    def post(self, request, pk):
        tenancy = get_object_or_404(Tenancy, pk=pk, landlord=request.user)
        data = TenancyEndSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        tenancy = services.end_tenancy(tenancy, **data.validated_data)
        return Response(TenancyListSerializer(tenancy).data)


# ================================================================ rent record actions

class RentPaymentCreateView(APIView):
    throttle_scope = "uploads"

    @extend_schema(tags=["Rent record"], request={"multipart/form-data": RentPaymentCreateSerializer},
                   responses={201: RentPaymentSerializer}, summary="Tenant: submit payment (online + receipt, or cash)")
    def post(self, request, pk):
        inst = get_object_or_404(RentInstallment, pk=pk, tenancy__tenant=request.user)
        data = RentPaymentCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        payment = services.submit_rent(request.user, inst, **data.validated_data)
        payment.installment.refresh_from_db(fields=["status"])
        return Response(RentPaymentSerializer(payment).data, status=status.HTTP_201_CREATED)


class _CashReview(APIView):
    received: bool

    def post(self, request, pk):
        payment = get_object_or_404(RentPayment, pk=pk, tenancy__landlord=request.user)
        payment = services.review_cash(payment, received=self.received, by=request.user)
        payment.installment.refresh_from_db(fields=["status"])
        return Response(RentPaymentSerializer(payment).data)


@extend_schema(tags=["Rent record"], request=None, responses=RentPaymentSerializer, summary="Landlord: confirm received")
class RentPaymentConfirmView(_CashReview):
    received = True


@extend_schema(tags=["Rent record"], request=None, responses=RentPaymentSerializer, summary="Landlord: not received")
class RentPaymentRejectView(_CashReview):
    received = False


class RentReminderView(APIView):
    @extend_schema(tags=["Rent record"], request=None, responses={204: None},
                   summary="Landlord: send reminder (once a day per month)")
    def post(self, request, pk):
        services.send_reminder(get_object_or_404(RentInstallment, pk=pk, tenancy__landlord=request.user), request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class RentReceiptView(APIView):
    @extend_schema(tags=["Rent record"], responses={(200, "application/octet-stream"): bytes},
                   summary="Download a receipt (landlord or tenant only)")
    def get(self, request, pk):
        user = request.user
        payment = get_object_or_404(RentPayment.objects.filter(Q(tenancy__landlord=user) | Q(tenancy__tenant=user)),
                                    pk=pk, receipt__gt="")
        content_type = mimetypes.guess_type(payment.receipt.name)[0] or "application/octet-stream"
        response = FileResponse(payment.receipt.open("rb"), content_type=content_type)
        extension = os.path.splitext(payment.receipt.name)[1]
        response["Content-Disposition"] = f'inline; filename="receipt-{payment.pk}{extension}"'
        response["Cache-Control"] = "private, no-store"
        return response
