"""Payment gateways.

Every gateway does two things:
  checkout(payment, request) -> {"type": "redirect", "url": "..."}   where the app sends the user to pay
  parse_callback(request)    -> GatewayResult                         the gateway's answer, after checking it is genuine

JazzCash, Easypaisa and card providers plug in later as subclasses (they need merchant accounts).
Until then TestGateway lets the whole flow run in development; it refuses to load when DEBUG is off.
"""
from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.urls import reverse
from django.utils.module_loading import import_string
from rest_framework import exceptions


@dataclass(frozen=True)
class GatewayResult:
    payment_public_id: str
    succeeded: bool
    amount: Decimal
    reference: str          # the gateway's own transaction id
    raw: dict               # stored for audits (never card numbers)


class PaymentGateway:
    name = "base"

    def checkout(self, payment, request) -> dict:
        raise NotImplementedError

    def parse_callback(self, request) -> GatewayResult:
        raise NotImplementedError


def sign(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


class TestGateway(PaymentGateway):
    """Development only. The checkout page has Pay and Fail buttons; its callback is signed like a real one."""

    name = "test"

    def __init__(self):
        if not settings.DEBUG:
            raise ImproperlyConfigured("TestGateway is for development. Configure a real gateway in PAYMENTS.")
        self.secret = settings.PAYMENTS["TEST_GATEWAY_SECRET"]

    def checkout(self, payment, request) -> dict:
        url = reverse("test-gateway-page", args=[payment.public_id])
        return {"type": "redirect", "url": request.build_absolute_uri(url)}

    def callback_body(self, payment, succeeded: bool) -> bytes:
        return json.dumps({
            "payment_id": str(payment.public_id), "status": "paid" if succeeded else "failed",
            "amount": str(payment.amount), "transaction_id": f"TEST-{payment.public_id.hex[:12].upper()}",
        }, sort_keys=True).encode()

    def parse_callback(self, request) -> GatewayResult:
        body = request.body
        given = request.headers.get("X-Signature", "")
        if not hmac.compare_digest(given, sign(body, self.secret)):
            raise exceptions.PermissionDenied("Bad signature.", code="bad_signature")
        try:
            data = json.loads(body)
            return GatewayResult(payment_public_id=data["payment_id"], succeeded=data["status"] == "paid",
                                 amount=Decimal(data["amount"]), reference=data["transaction_id"], raw=data)
        except (ValueError, KeyError, ArithmeticError):
            raise exceptions.ValidationError("Malformed callback.")


def gateway_for(method: str) -> PaymentGateway:
    return import_string(settings.PAYMENTS["GATEWAYS"][method])()


def gateway_by_name(name: str) -> PaymentGateway:
    for path in set(settings.PAYMENTS["GATEWAYS"].values()):
        cls = import_string(path)
        if cls.name == name:
            return cls()
    raise exceptions.NotFound("Unknown gateway.")
