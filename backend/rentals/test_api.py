"""API tests for visits, Mark as rented, Rented by me and the rent record.

Run:  python manage.py test rentals
"""
from pathlib import Path
import io
import shutil
import tempfile
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.functional import empty
from PIL import Image
from rest_framework.test import APITestCase

from accounts.models import User
from accounts.services import issue_tokens
from communication.models import Notification
from listings.models import Area, City, Property

from . import services
from .models import RentInstallment, RentPayment, Tenancy, VisitRequest
from .storage import private_storage

TMP = tempfile.mkdtemp()
STORAGES = {**settings.STORAGES, "private": {"BACKEND": "django.core.files.storage.FileSystemStorage",
                                             "OPTIONS": {"location": f"{TMP}/private"}}}


def image_upload(name="receipt.jpg"):
    buffer = io.BytesIO()
    Image.new("RGB", (800, 600), "white").save(buffer, format="JPEG")
    buffer.name = name
    buffer.seek(0)
    return buffer


@override_settings(MEDIA_ROOT=f"{TMP}/media", STORAGES=STORAGES)
class RentalsApiTest(APITestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        private_storage._wrapped = empty  # pick up the temporary private folder

    @classmethod
    def tearDownClass(cls):
        private_storage._wrapped = empty
        shutil.rmtree(TMP, ignore_errors=True)
        super().tearDownClass()

    @classmethod
    def setUpTestData(cls):
        now = timezone.now()
        make = lambda phone, email, name: User.objects.create_user(phone, email, name, phone_verified_at=now)
        cls.sara = make("+923001234567", "sara@email.com", "Sara Khan")         # landlord
        cls.usman = make("+923033333333", "usman@email.com", "Usman Tariq")     # visitor → tenant
        cls.hamza = make("+923044444444", "hamza@email.com", "Hamza Ali")       # other visitor
        cls.bilal = make("+923022222222", "bilal@email.com", "Bilal Ahmed")     # stranger
        area = Area.objects.create(city=City.objects.create(name="Lahore"), name="Gulberg")
        cls.shop = Property.objects.create(owner=cls.sara, property_type_id="shop", floor_level=0, area=area,
                                           size_value=400, size_unit="sqft", monthly_rent=120000, status="approved",
                                           submitted_at=now, approved_at=now)

    def setUp(self):
        cache.clear()

    # ---------- helpers
    def login(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {issue_tokens(user)[0]}")

    def request_visit(self, user, days=3):
        self.login(user)
        return self.client.post(reverse("visit-create", args=[self.shop.public_id]),
                                {"preferred_date": str(services.today() + timedelta(days=days)),
                                 "preferred_slot": "afternoon"}, format="json")

    def rent_to_usman(self, start_offset=-2):
        visit_id = self.request_visit(self.usman).data["id"]
        self.request_visit(self.hamza)
        self.login(self.sara)
        start = services.add_months(services.today().replace(day=1), start_offset)
        r = self.client.post(reverse("tenancy-create", args=[self.shop.public_id]),
                             {"visit_request_id": visit_id, "due_day": 5, "start_month": start.strftime("%Y-%m")},
                             format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return r.data

    # ================================================================ visits
    def test_request_visit_rules_and_notification(self):
        r = self.request_visit(self.usman)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["status"], "requested")
        note = Notification.objects.get(user=self.sara)
        self.assertEqual((note.type, note.actor, note.visit_request_id), ("visit_request", self.usman, r.data["id"]))
        self.assertEqual(self.request_visit(self.usman).status_code, 409, "one open request per person")
        self.assertEqual(self.request_visit(self.sara).status_code, 403, "not on your own listing")
        self.assertEqual(self.request_visit(self.hamza, days=-1).status_code, 400, "no past dates")

    def test_landlord_schedules_declines_and_others_cant(self):
        visit_id = self.request_visit(self.usman).data["id"]
        self.login(self.bilal)
        later = (timezone.now() + timedelta(days=2)).isoformat()
        self.assertEqual(self.client.post(reverse("visit-schedule", args=[visit_id]), {"scheduled_at": later},
                                          format="json").status_code, 404)
        self.login(self.sara)
        r = self.client.get(reverse("property-visits", args=[self.shop.public_id]), {"status": "requested"})
        self.assertEqual([v["requester"]["full_name"] for v in r.data["results"]], ["Usman Tariq"])
        past = (timezone.now() - timedelta(hours=1)).isoformat()
        self.assertEqual(self.client.post(reverse("visit-schedule", args=[visit_id]), {"scheduled_at": past},
                                          format="json").status_code, 400)
        r = self.client.post(reverse("visit-schedule", args=[visit_id]), {"scheduled_at": later}, format="json")
        self.assertEqual(r.data["status"], "scheduled")
        self.assertTrue(Notification.objects.filter(user=self.usman, type="visit_scheduled").exists())
        self.assertEqual(self.client.post(reverse("visit-decline", args=[visit_id])).status_code, 409,
                         "only a new request can be declined")

    def test_visitor_cancels_and_stranger_cannot(self):
        visit_id = self.request_visit(self.usman).data["id"]
        self.login(self.bilal)
        self.assertEqual(self.client.post(reverse("visit-cancel", args=[visit_id])).status_code, 404)
        self.login(self.usman)
        self.assertEqual(self.client.post(reverse("visit-cancel", args=[visit_id])).data["status"], "cancelled")
        self.assertTrue(Notification.objects.filter(user=self.sara, type="visit_cancelled").exists())
        self.assertEqual(self.request_visit(self.usman).status_code, 201, "can ask again after cancelling")

    # ================================================================ Mark as rented
    def test_mark_as_rented(self):
        self.request_visit(self.usman)
        self.request_visit(self.hamza)
        self.login(self.sara)
        names = [c["user"]["full_name"] for c in self.client.get(reverse("tenant-candidates",
                                                                         args=[self.shop.public_id])).data]
        self.assertCountEqual(names, ["Usman Tariq", "Hamza Ali"])

        visit = VisitRequest.objects.get(requester=self.usman, status="requested")
        start = services.add_months(services.today().replace(day=1), -2)
        r = self.client.post(reverse("tenancy-create", args=[self.shop.public_id]),
                             {"visit_request_id": visit.pk, "due_day": 5, "start_month": start.strftime("%Y-%m")},
                             format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data["total_months"], r.data["monthly_rent"]), (12, 120000.0))
        self.assertEqual(r.data["months"][0]["status"], "due", "months already past are due, not upcoming")
        self.assertEqual(r.data["months"][-1]["status"], "upcoming")
        self.shop.refresh_from_db()
        self.assertEqual(self.shop.status, "rented")
        self.assertEqual(VisitRequest.objects.get(pk=visit.pk).status, "completed")
        self.assertEqual(VisitRequest.objects.get(requester=self.hamza).status, "cancelled")
        self.assertTrue(Notification.objects.filter(user=self.usman, type="tenancy_started").exists())
        self.assertTrue(Notification.objects.filter(user=self.hamza, type="visit_cancelled").exists())
        r = self.client.post(reverse("tenancy-create", args=[self.shop.public_id]),
                             {"visit_request_id": visit.pk, "due_day": 5, "start_month": "2030-01"}, format="json")
        self.assertEqual(r.status_code, 409, "already rented")

    def test_only_owner_can_mark_rented(self):
        visit_id = self.request_visit(self.usman).data["id"]
        r = self.client.post(reverse("tenancy-create", args=[self.shop.public_id]),
                             {"visit_request_id": visit_id, "due_day": 5, "start_month": "2027-01"}, format="json")
        self.assertEqual(r.status_code, 404)

    # ================================================================ rent record
    def test_rent_record_both_roles_and_privacy(self):
        tenancy_id = self.rent_to_usman()["id"]
        self.login(self.sara)
        landlord = self.client.get(reverse("tenancy-detail", args=[tenancy_id])).data
        self.assertEqual((landlord["my_role"], landlord["other_party"]["full_name"]), ("landlord", "Usman Tariq"))
        self.assertEqual(landlord["current"]["actions"], ["send_reminder"])
        self.login(self.usman)
        tenant = self.client.get(reverse("tenancy-detail", args=[tenancy_id])).data
        self.assertEqual((tenant["my_role"], tenant["current"]["actions"]), ("tenant", ["submit_payment"]))
        self.assertEqual(self.client.get(reverse("my-tenancies")).data["results"][0]["id"], tenancy_id)
        self.login(self.bilal)
        self.assertEqual(self.client.get(reverse("tenancy-detail", args=[tenancy_id])).status_code, 404)

    def test_cash_payment_confirm_and_not_received(self):
        tenancy_id = self.rent_to_usman()["id"]
        first = RentInstallment.objects.filter(tenancy_id=tenancy_id).order_by("period_month").first()
        pay_url = reverse("rent-payment-create", args=[first.pk])
        self.login(self.sara)
        self.assertEqual(self.client.post(pay_url, {"method": "cash", "paid_on": str(services.today())}).status_code,
                         404, "the landlord can't submit rent")
        self.login(self.usman)
        r = self.client.post(pay_url, {"method": "cash", "paid_on": str(services.today()), "amount": 1})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data["amount"], r.data["installment_status"]), (120000.0, "awaiting_confirmation"),
                         "amount always equals the month's rent")
        self.assertEqual(self.client.post(pay_url, {"method": "cash", "paid_on": str(services.today())}).status_code, 409)
        self.assertEqual(self.client.post(reverse("rent-payment-confirm", args=[r.data["id"]])).status_code, 404,
                         "the tenant can't confirm")

        self.login(self.sara)
        detail = self.client.get(reverse("tenancy-detail", args=[tenancy_id])).data
        self.assertEqual(detail["current"]["actions"], ["confirm_received", "not_received"])
        self.assertEqual(self.client.post(reverse("rent-payment-reject", args=[r.data["id"]])).data["installment_status"], "due")
        self.assertTrue(Notification.objects.filter(user=self.usman, type="payment_rejected").exists())

        self.login(self.usman)
        second = self.client.post(pay_url, {"method": "cash", "paid_on": str(services.today())}).data
        self.login(self.sara)
        self.assertEqual(self.client.post(reverse("rent-payment-confirm", args=[second["id"]])).data["installment_status"], "paid")
        detail = self.client.get(reverse("tenancy-detail", args=[tenancy_id])).data
        self.assertEqual(detail["paid_count"], 1)
        self.assertEqual([(h["status"], h["confirmed_by"]) for h in detail["history"]],
                         [("paid", "you"), ("not_received", "you")])

    def test_online_payment_with_private_receipt(self):
        tenancy_id = self.rent_to_usman()["id"]
        first = RentInstallment.objects.filter(tenancy_id=tenancy_id).order_by("period_month").first()
        url = reverse("rent-payment-create", args=[first.pk])
        self.login(self.usman)
        self.assertEqual(self.client.post(url, {"method": "online", "paid_on": str(services.today())}).status_code, 400)
        fake = io.BytesIO(b"not a receipt" * 20)
        fake.name = "r.jpg"
        self.assertEqual(self.client.post(url, {"method": "online", "paid_on": str(services.today()), "receipt": fake},
                                          format="multipart").status_code, 400)
        r = self.client.post(url, {"method": "online", "paid_on": str(services.today()), "receipt": image_upload()},
                             format="multipart")
        self.assertEqual((r.status_code, r.data["status"], r.data["installment_status"]), (201, "confirmed", "paid"))
        self.assertTrue(Notification.objects.filter(user=self.sara, type="payment_confirmed").exists())

        payment = RentPayment.objects.get(pk=r.data["id"])
        self.assertTrue(payment.receipt.name.endswith(".webp"))
        self.assertTrue(Path(payment.receipt.path).resolve().is_relative_to(Path(TMP, "private").resolve()),
                        "receipts are outside the public media folder")
        receipt_url = reverse("rent-payment-receipt", args=[payment.pk])
        for user, code in ((self.usman, 200), (self.sara, 200), (self.bilal, 404)):
            self.login(user)
            response = self.client.get(receipt_url)
            self.assertEqual(response.status_code, code)
            if code == 200:
                self.assertEqual(response["Cache-Control"], "private, no-store")
                self.assertTrue(b"".join(response.streaming_content).startswith(b"RIFF"), "WebP file")

    def test_pdf_receipt(self):
        tenancy_id = self.rent_to_usman()["id"]
        first = RentInstallment.objects.filter(tenancy_id=tenancy_id).order_by("period_month").first()
        pdf = io.BytesIO(b"%PDF-1.4\n%fake but starts like a pdf\n")
        pdf.name = "bank.pdf"
        self.login(self.usman)
        r = self.client.post(reverse("rent-payment-create", args=[first.pk]),
                             {"method": "online", "paid_on": str(services.today()), "receipt": pdf}, format="multipart")
        self.assertEqual(r.status_code, 201, r.data)

    def test_reminder_once_a_day_and_only_when_due(self):
        tenancy_id = self.rent_to_usman()["id"]
        months = list(RentInstallment.objects.filter(tenancy_id=tenancy_id).order_by("period_month"))
        self.login(self.sara)
        self.assertEqual(self.client.post(reverse("rent-remind", args=[months[0].pk])).status_code, 204)
        r = self.client.post(reverse("rent-remind", args=[months[0].pk]))
        self.assertEqual(r.status_code, 429)
        self.assertIn("retry_after_seconds", r.data["error"])
        self.assertEqual(self.client.post(reverse("rent-remind", args=[months[-1].pk])).status_code, 409,
                         "a future month isn't due yet")
        self.assertEqual(Notification.objects.filter(user=self.usman, type="rent_reminder").count(), 1)
        self.login(self.usman)
        self.assertEqual(self.client.post(reverse("rent-remind", args=[months[0].pk])).status_code, 404)

    def test_end_tenancy_relists_the_shop(self):
        data = self.rent_to_usman(start_offset=0)
        end = services.add_months(services.today().replace(day=1), 2).strftime("%Y-%m")
        self.login(self.sara)
        r = self.client.post(reverse("tenancy-end", args=[data["id"]]), {"end_month": end}, format="json")
        self.assertEqual((r.status_code, r.data["status"], r.data["end_month"]), (200, "ended", end))
        self.assertEqual(RentInstallment.objects.filter(tenancy_id=data["id"]).count(), 3)
        self.shop.refresh_from_db()
        self.assertEqual(self.shop.status, "approved")
        self.assertEqual(Tenancy.objects.get(pk=data["id"]).status, "ended")

    def test_mark_rent_due_command(self):
        from django.core.management import call_command
        tenancy_id = self.rent_to_usman()["id"]
        RentInstallment.objects.filter(tenancy_id=tenancy_id).update(status="upcoming")
        call_command("mark_rent_due", stdout=io.StringIO())
        due = RentInstallment.objects.filter(tenancy_id=tenancy_id, status="due").count()
        self.assertEqual(due, RentInstallment.objects.filter(tenancy_id=tenancy_id,
                                                             due_date__lte=services.today()).count())
