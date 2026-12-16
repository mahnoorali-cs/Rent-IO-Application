import html

from django.conf import settings
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from listings.models import Property

from . import services
from .gateways import gateway_by_name, gateway_for
from .models import Payment, PaymentStatus, PlanKind, PricingPlan
from .serializers import (BoostSerializer, ListingFeeSerializer, PaymentSerializer, PaymentWithCheckoutSerializer,
                          PricingPlanSerializer, SubmitResultSerializer, SubmitSerializer)


def my_property(request, public_id) -> Property:
    return get_object_or_404(Property.objects.filter(owner=request.user), public_id=public_id)


@extend_schema(tags=["Billing"], summary="Boost packages and the listing fee",
               parameters=[OpenApiParameter("kind", str, enum=["boost", "listing_fee"])])
class PricingPlanListView(generics.ListAPIView):
    permission_classes = [AllowAny]
    pagination_class = None
    serializer_class = PricingPlanSerializer

    def get_queryset(self):
        qs = PricingPlan.objects.filter(is_active=True).order_by("kind", "price")
        if kind := self.request.query_params.get("kind"):
            qs = qs.filter(kind=kind)
        return qs


class ListingFeeView(APIView):
    @extend_schema(tags=["Billing"], responses=ListingFeeSerializer,
                   summary='"Your first listing is free" / "PKR 500" line')
    def get(self, request):
        return Response({"free_listing_available": services.free_listing_available(request.user),
                         "amount": services.listing_fee_plan().price})


class SubmitView(APIView):
    @extend_schema(tags=["My properties"], request=SubmitSerializer, responses={200: SubmitResultSerializer,
                   201: SubmitResultSerializer}, summary="Post property step 3: submit (pay the fee if needed)")
    def post(self, request, public_id):
        prop = my_property(request, public_id)
        data = SubmitSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        payment = services.submit_listing(prop, method=data.validated_data.get("payment_method"), request=request)
        prop.refresh_from_db(fields=["status"])
        body = {"status": prop.status,
                "payment": PaymentWithCheckoutSerializer(payment).data if payment else None}
        return Response(body, status=status.HTTP_201_CREATED if payment else status.HTTP_200_OK)


class BoostView(APIView):
    @extend_schema(tags=["Billing"], request=BoostSerializer, responses={201: PaymentWithCheckoutSerializer},
                   summary="Boost listing: start the payment")
    def post(self, request, public_id):
        data = BoostSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        payment = services.buy_boost(my_property(request, public_id), plan_code=data.validated_data["plan_code"],
                                     method=data.validated_data["payment_method"], request=request)
        return Response(PaymentWithCheckoutSerializer(payment).data, status=status.HTTP_201_CREATED)


@extend_schema(tags=["Billing"], summary="Check a payment after returning from the gateway")
class PaymentDetailView(generics.RetrieveAPIView):
    serializer_class = PaymentSerializer
    lookup_field = "public_id"
    queryset = Payment.objects.none()

    def get_queryset(self):
        return Payment.objects.filter(user=self.request.user).select_related("property", "pricing_plan", "boost")


class WebhookView(APIView):
    """Called by the gateway's server, not by the app: no login, the signature proves who sent it."""

    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(tags=["Billing"], request=None, responses={200: None}, summary="Gateway callback (server to server)")
    def post(self, request, gateway):
        result = gateway_by_name(gateway).parse_callback(request)
        services.apply_gateway_result(result)
        return Response({"received": True})


# ---------------------------------------------------------------- development only: the test gateway's pages

PAGE = """<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Test payment</title><style>body{{font:16px system-ui;max-width:420px;margin:40px auto;padding:0 16px}}
button{{font:600 16px system-ui;width:100%;padding:14px;margin:6px 0;border-radius:10px;border:2px solid #111}}
.pay{{background:#FFD23F}}</style></head><body>
<h2>Test payment</h2><p>{what}<br><b>PKR {amount}</b> by {method}</p><p>{note}</p>{buttons}</body></html>"""


class TestGatewayPageView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    parser_classes = [FormParser, MultiPartParser]

    def initial(self, request, *args, **kwargs):
        if not settings.DEBUG:
            raise Http404  # development only
        super().initial(request, *args, **kwargs)

    def _payment(self, public_id):
        return get_object_or_404(Payment.objects.select_related("pricing_plan"), public_id=public_id)

    @extend_schema(exclude=True)
    def get(self, request, public_id):
        payment = self._payment(public_id)
        what = "Listing fee" if payment.plan_kind == PlanKind.LISTING_FEE else f"Boost: {payment.pricing_plan.name}"
        open_ = payment.status == PaymentStatus.INITIATED
        buttons = ('<form method="post"><button class="pay" name="result" value="paid">Pay</button>'
                   '<button name="result" value="failed">Fail</button></form>') if open_ else ""
        note = "This page exists only in development." if open_ else f"Payment is {payment.status}."
        page = PAGE.format(what=html.escape(what), amount=payment.amount, method=html.escape(payment.method),
                           note=note, buttons=buttons)
        return HttpResponse(page)

    @extend_schema(exclude=True)
    def post(self, request, public_id):
        payment = self._payment(public_id)
        gateway = gateway_for(payment.method)
        body = gateway.callback_body(payment, succeeded=request.data.get("result") == "paid")
        result = gateway.parse_callback(_SignedRequest(body, gateway.secret))
        payment = services.apply_gateway_result(result)
        word = "successful" if payment.status == PaymentStatus.SUCCEEDED else "failed"
        return HttpResponse(PAGE.format(what=f"Payment {word}", amount=payment.amount,
                                        method=html.escape(payment.method), note="You can go back to the app.",
                                        buttons=""))


class _SignedRequest:
    """Lets the test page go through exactly the same signature check as a real callback."""

    def __init__(self, body: bytes, secret: str):
        from .gateways import sign
        self.body = body
        self.headers = {"X-Signature": sign(body, secret)}
