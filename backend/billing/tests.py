"""API tests for submit, listing fee, boosts, payments and the gateway callback.

Run:  python manage.py test billing
"""
import json
import shutil
import tempfile
from datetime import timedelta

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import User
from accounts.services import issue_tokens
from listings.models import Area, City, Property, PropertyMedia

from .gateways import sign
from .models import Payment, PropertyBoost

MEDIA_ROOT = tempfile.mkdtemp()
SECRET = "dev-only-test-gateway-secret"


@override_settings(MEDIA_ROOT=MEDIA_ROOT, DEBUG=True)
class BillingApiTest(APITestCase):
    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)
        super().tearDownClass()

    @classmethod
    def setUpTestData(cls):
        now = timezone.now()
        cls.sara = User.objects.create_user("+923001234567", "sara@email.com", "Sara Khan", phone_verified_at=now)
        cls.ahmed = User.objects.create_user("+923217654321", "ahmed@email.com", "Ahmed Raza", phone_verified_at=now)
        cls.area = Area.objects.create(city=City.objects.create(name="Lahore"), name="Johar Town")

    def setUp(self):
        cache.clear()
        self.login(self.sara)

    # ---------- helpers
    def login(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {issue_tokens(user)[0]}")

    def listing(self, owner=None, status="draft", **kw):
        base = dict(owner=owner or self.sara, property_type_id="flat", area=self.area, size_value=900,
                    size_unit="sqft", monthly_rent=40000, status=status)
        if status not in ("draft", "pending_payment"):
            base["submitted_at"] = timezone.now()
        if status in ("approved", "rented"):
            base["approved_at"] = timezone.now()
        base.update(kw)
        prop = Property.objects.create(**base)
        PropertyMedia.objects.create(property=prop, media_type="photo", file=f"p/{prop.public_id}.webp",
                                     mime_type="image/webp", size_bytes=100)
        return prop

    def submit(self, prop, **body):
        return self.client.post(reverse("property-submit", args=[prop.public_id]), body, format="json")

    def pay(self, payment_id, result="paid"):
        return self.client.post(reverse("test-gateway-page", args=[payment_id]), {"result": result})

    def webhook(self, payload: dict, secret=SECRET):
        body = json.dumps(payload, sort_keys=True).encode()
        return self.client.generic("POST", reverse("payment-webhook", args=["test"]), body,
                                   content_type="application/json", HTTP_X_SIGNATURE=sign(body, secret))

    # ---------- plans and fee
    def test_pricing_plans(self):
        r = self.client.get(reverse("pricing-plans"), {"kind": "boost"})
        self.assertEqual([(p["code"], p["price"]) for p in r.data],
                         [("boost_7d", 300.0), ("boost_15d", 550.0), ("boost_30d", 1000.0)])

    def test_first_listing_is_free(self):
        self.assertTrue(self.client.get(reverse("listing-fee")).data["free_listing_available"])
        prop = self.listing()
        r = self.submit(prop)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data, {"status": "pending_review", "payment": None})
        prop.refresh_from_db()
        self.assertTrue(prop.is_free_listing)
        self.assertIsNotNone(prop.submitted_at)
        self.assertEqual(self.client.get(reverse("listing-fee")).data,
                         {"free_listing_available": False, "amount": 500.0})

    def test_incomplete_listing_lists_missing_fields(self):
        prop = Property.objects.create(owner=self.sara, property_type_id="flat", status="draft")
        r = self.submit(prop)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(set(r.data["error"]["fields"]), {"area_id", "size_value", "size_unit", "monthly_rent", "photos"})

    # ---------- paid listing through the test gateway
    def test_second_listing_pays_500_then_goes_to_review(self):
        self.submit(self.listing())  # uses the free one
        prop = self.listing()
        self.assertEqual(self.submit(prop).status_code, 400, "payment method required")
        r = self.submit(prop, payment_method="jazzcash")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["status"], "pending_payment")
        payment = r.data["payment"]
        self.assertEqual((payment["amount"], payment["status"], payment["plan_kind"]), (500.0, "initiated", "listing_fee"))
        self.assertIn("/payments/test-gateway/", payment["checkout"]["url"])

        page = self.client.get(reverse("test-gateway-page", args=[payment["public_id"]]))
        self.assertContains(page, "Listing fee")
        self.assertContains(self.pay(payment["public_id"]), "Payment successful")
        prop.refresh_from_db()
        self.assertEqual(prop.status, "pending_review")
        r = self.client.get(reverse("payment-detail", args=[payment["public_id"]]))
        self.assertEqual((r.data["status"], r.data["listing_status"]), ("succeeded", "pending_review"))

    def test_failed_payment_can_be_retried(self):
        self.submit(self.listing())
        prop = self.listing()
        first = self.submit(prop, payment_method="card").data["payment"]["public_id"]
        self.assertContains(self.pay(first, "failed"), "Payment failed")
        prop.refresh_from_db()
        self.assertEqual(prop.status, "pending_payment")
        second = self.submit(prop, payment_method="easypaisa").data["payment"]["public_id"]
        self.pay(second)
        prop.refresh_from_db()
        self.assertEqual(prop.status, "pending_review")
        self.assertEqual(Payment.objects.filter(property=prop, status="succeeded").count(), 1)

    def test_rejected_listing_resubmits_without_paying_again(self):
        prop = self.listing(status="rejected", rejection_reason="Photos are blurry.", is_free_listing=True)
        r = self.submit(prop)
        self.assertEqual(r.data, {"status": "pending_review", "payment": None})
        prop.refresh_from_db()
        self.assertIsNone(prop.rejection_reason)

    def test_cannot_submit_twice_or_someone_elses(self):
        prop = self.listing(status="pending_review")
        self.assertEqual(self.submit(prop).status_code, 409)
        self.assertEqual(self.submit(self.listing(owner=self.ahmed)).status_code, 404)

    # ---------- the gateway callback
    def test_webhook_checks_signature_amount_and_is_idempotent(self):
        self.submit(self.listing())
        prop = self.listing()
        pid = self.submit(prop, payment_method="jazzcash").data["payment"]["public_id"]
        good = {"payment_id": pid, "status": "paid", "amount": "500.00", "transaction_id": "JC-1"}
        self.client.credentials()  # the gateway has no login

        self.assertEqual(self.webhook(good, secret="forged").status_code, 403)
        self.assertEqual(self.webhook({**good, "amount": "5.00"}).status_code, 400)
        self.assertEqual(Payment.objects.get(public_id=pid).status, "initiated")

        self.assertEqual(self.webhook(good).status_code, 200)
        self.assertEqual(self.webhook(good).status_code, 200, "a repeated callback is accepted and ignored")
        payment = Payment.objects.get(public_id=pid)
        self.assertEqual((payment.status, payment.gateway_reference), ("succeeded", "JC-1"))
        self.assertEqual(self.webhook({**good, "status": "failed"}).status_code, 200)
        self.assertEqual(Payment.objects.get(public_id=pid).status, "succeeded", "a late failure can't undo a payment")

    # ---------- boosts
    def test_boost_only_for_live_listings(self):
        r = self.client.post(reverse("property-boost", args=[self.listing().public_id]),
                             {"plan_code": "boost_7d", "payment_method": "jazzcash"}, format="json")
        self.assertEqual(r.status_code, 409)

    def test_boosts_run_back_to_back(self):
        prop = self.listing(status="approved")
        url = reverse("property-boost", args=[prop.public_id])
        first = self.client.post(url, {"plan_code": "boost_7d", "payment_method": "jazzcash"}, format="json")
        self.assertEqual((first.status_code, first.data["amount"]), (201, 300.0))
        self.pay(first.data["public_id"])
        prop.refresh_from_db()
        first_end = prop.boosted_until
        self.assertAlmostEqual(first_end, timezone.now() + timedelta(days=7), delta=timedelta(minutes=1))

        second = self.client.post(url, {"plan_code": "boost_30d", "payment_method": "card"}, format="json")
        self.pay(second.data["public_id"])
        prop.refresh_from_db()
        self.assertEqual(prop.boosted_until, first_end + timedelta(days=30))
        boosts = list(PropertyBoost.objects.order_by("starts_at"))
        self.assertEqual(boosts[1].starts_at, boosts[0].ends_at)
        r = self.client.get(reverse("payment-detail", args=[second.data["public_id"]]))
        self.assertIsNotNone(r.data["boost_ends_at"])

    def test_bad_plan_and_other_peoples_payments(self):
        prop = self.listing(status="approved")
        r = self.client.post(reverse("property-boost", args=[prop.public_id]),
                             {"plan_code": "listing_fee", "payment_method": "card"}, format="json")
        self.assertEqual(r.status_code, 400)
        pid = self.client.post(reverse("property-boost", args=[prop.public_id]),
                               {"plan_code": "boost_7d", "payment_method": "card"}, format="json").data["public_id"]
        self.login(self.ahmed)
        self.assertEqual(self.client.get(reverse("payment-detail", args=[pid])).status_code, 404)
