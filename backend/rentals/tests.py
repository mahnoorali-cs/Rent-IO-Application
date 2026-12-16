"""Checks that the database enforces Rent IO's rules.

Run:  python manage.py test rentals
Every "rejects" test tries to save bad data and expects the database to refuse it.
"""
from datetime import date, timedelta
from decimal import Decimal

from django.db import IntegrityError, InternalError, transaction
from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from billing.models import Payment, PricingPlan, PropertyBoost
from communication.models import Conversation, Message, Notification
from listings.models import Area, City, Favourite, Property, PropertyMedia, PropertyType, Society
from matching.models import Requirement
from rentals.models import RentInstallment, RentPayment, Tenancy, VisitRequest

DB_ERRORS = (IntegrityError, InternalError)


class DatabaseRulesTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        now = timezone.now()
        cls.sara = User.objects.create_user("+923001234567", "sara@email.com", "Sara Khan")
        cls.ahmed = User.objects.create_user("+923217654321", "ahmed@email.com", "Ahmed Raza")
        cls.bilal = User.objects.create_user("+923022222222", "bilal@email.com", "Bilal Ahmed")
        cls.usman = User.objects.create_user("+923033333333", "usman@email.com", "Usman Tariq")

        for code, cat, name in [("house", "residential", "House"), ("hostel_room", "residential", "Hostel room"),
                                ("flat", "residential", "Flat"), ("shop", "commercial", "Shop")]:
            PropertyType.objects.get_or_create(code=code, defaults={"category": cat, "name": name})
        cls.lahore = City.objects.create(name="Lahore")
        cls.johar = Area.objects.create(city=cls.lahore, name="Johar Town")
        cls.gulberg = Area.objects.create(city=cls.lahore, name="Gulberg")
        cls.block_j = Society.objects.create(area=cls.johar, name="Block J")
        cls.liberty = Society.objects.create(area=cls.gulberg, name="Liberty Market")

        cls.fee = PricingPlan.objects.get(code="listing_fee")
        cls.boost7 = PricingPlan.objects.get(code="boost_7d")

        cls.house = Property.objects.create(
            owner=cls.sara, property_type_id="house", rent_scope="whole", total_portions=1, total_storeys=2,
            area=cls.johar, society=cls.block_j, size_value=5, size_unit="marla", bedrooms=4, bathrooms=3,
            monthly_rent=55000, is_free_listing=True, status="approved", submitted_at=now, approved_at=now)
        cls.shop = Property.objects.create(
            owner=cls.sara, property_type_id="shop", floor_level=0, area=cls.gulberg, society=cls.liberty,
            size_value=400, size_unit="sqft", monthly_rent=120000, status="approved", submitted_at=now, approved_at=now)
        cls.tenancy = Tenancy.objects.create(property=cls.house, landlord=cls.sara, tenant=cls.bilal,
                                             monthly_rent=55000, due_day=5, start_month=date(2026, 7, 1),
                                             end_month=date(2027, 6, 1))
        cls.dec = RentInstallment.objects.create(tenancy=cls.tenancy, period_month=date(2026, 12, 1),
                                                 due_date=date(2026, 12, 5), amount_due=55000, status="due")
        cls.chat = Conversation.objects.create(property=cls.house, landlord=cls.sara, customer=cls.ahmed)

    def assertRejected(self, fn):
        with self.assertRaises(DB_ERRORS), transaction.atomic():
            fn()

    def make_property(self, **kw):
        base = dict(owner=self.ahmed, area=self.johar, size_value=5, size_unit="marla", monthly_rent=30000)
        base.update(kw)
        return Property.objects.create(**base)

    # ---------- listings
    def test_size_in_sqft_is_generated(self):
        self.house.refresh_from_db()
        self.assertEqual(self.house.size_sqft, Decimal("1125.00"))

    def test_rejects_hostel_without_room_type(self):
        self.assertRejected(lambda: self.make_property(property_type_id="hostel_room"))

    def test_rejects_shop_without_floor_level(self):
        self.assertRejected(lambda: self.make_property(property_type_id="shop"))

    def test_rejects_portion_without_position(self):
        self.assertRejected(lambda: self.make_property(property_type_id="house", rent_scope="portion",
                                                      total_portions=2, total_storeys=2))

    def test_rejects_society_from_another_area(self):
        self.assertRejected(lambda: self.make_property(property_type_id="flat", society=self.liberty))

    def test_rejects_second_free_listing(self):
        self.assertRejected(lambda: self.make_property(owner=self.sara, property_type_id="flat", is_free_listing=True))

    def test_rejects_rejected_status_without_reason(self):
        self.assertRejected(lambda: Property.objects.filter(pk=self.shop.pk).update(status="rejected"))

    def test_rejects_eleventh_photo(self):
        for i in range(10):
            PropertyMedia.objects.create(property=self.house, media_type="photo", file=f"p/{i}.jpg",
                                         mime_type="image/jpeg", size_bytes=1000, sort_order=i)
        self.assertRejected(lambda: PropertyMedia.objects.create(
            property=self.house, media_type="photo", file="p/x.jpg", mime_type="image/jpeg", size_bytes=1000, sort_order=9))

    def test_rejects_duplicate_favourite(self):
        Favourite.objects.create(user=self.ahmed, property=self.house)
        self.assertRejected(lambda: Favourite.objects.create(user=self.ahmed, property=self.house))

    # ---------- billing
    def test_rejects_payment_by_non_owner(self):
        self.assertRejected(lambda: Payment.objects.create(user=self.ahmed, property=self.shop, pricing_plan=self.boost7,
                                                           plan_kind="boost", amount=300, method="card"))

    def test_rejects_plan_kind_mismatch(self):
        self.assertRejected(lambda: Payment.objects.create(user=self.sara, property=self.shop, pricing_plan=self.fee,
                                                           plan_kind="boost", amount=300, method="card"))

    def test_boost_updates_cache_and_rejects_overlap(self):
        now = timezone.now()
        p1 = Payment.objects.create(user=self.sara, property=self.shop, pricing_plan=self.boost7, plan_kind="boost",
                                    amount=300, method="jazzcash", status="succeeded", paid_at=now)
        PropertyBoost.objects.create(property=self.shop, payment=p1, starts_at=now, ends_at=now + timedelta(days=7))
        self.shop.refresh_from_db()
        self.assertIsNotNone(self.shop.boosted_until)
        p2 = Payment.objects.create(user=self.sara, property=self.shop, pricing_plan=self.boost7, plan_kind="boost",
                                    amount=300, method="jazzcash", status="succeeded", paid_at=now)
        self.assertRejected(lambda: PropertyBoost.objects.create(property=self.shop, payment=p2,
                                                                 starts_at=now + timedelta(days=3),
                                                                 ends_at=now + timedelta(days=10)))

    # ---------- visits and tenancies
    def test_rejects_visit_to_own_listing(self):
        self.assertRejected(lambda: VisitRequest.objects.create(property=self.shop, requester=self.sara,
                                                                preferred_date=date(2026, 12, 20), preferred_slot="morning"))

    def test_rejects_second_open_visit_request(self):
        VisitRequest.objects.create(property=self.shop, requester=self.usman, preferred_date=date(2026, 12, 20),
                                    preferred_slot="morning")
        self.assertRejected(lambda: VisitRequest.objects.create(property=self.shop, requester=self.usman,
                                                                preferred_date=date(2026, 12, 21), preferred_slot="evening"))

    def test_rejects_tenancy_where_landlord_is_not_owner(self):
        self.assertRejected(lambda: Tenancy.objects.create(property=self.shop, landlord=self.ahmed, tenant=self.usman,
                                                           monthly_rent=1000, due_day=5, start_month=date(2027, 1, 1)))

    def test_rejects_overlapping_tenancy(self):
        Tenancy.objects.filter(pk=self.tenancy.pk).update(status="ended", ended_at=timezone.now())
        self.assertRejected(lambda: Tenancy.objects.create(property=self.house, landlord=self.sara, tenant=self.usman,
                                                           monthly_rent=1000, due_day=5, start_month=date(2027, 3, 1),
                                                           end_month=date(2028, 2, 1)))

    def test_rejects_due_day_31_and_mid_month_start(self):
        self.assertRejected(lambda: Tenancy.objects.create(property=self.shop, landlord=self.sara, tenant=self.usman,
                                                           monthly_rent=1000, due_day=31, start_month=date(2027, 1, 1)))
        self.assertRejected(lambda: Tenancy.objects.create(property=self.shop, landlord=self.sara, tenant=self.usman,
                                                           monthly_rent=1000, due_day=5, start_month=date(2027, 1, 15)))

    # ---------- rent record
    def test_cash_flow_awaiting_then_paid(self):
        pay = RentPayment.objects.create(tenancy=self.tenancy, installment=self.dec, submitted_by=self.bilal,
                                         method="cash", amount=55000, paid_on=date(2026, 12, 4))
        self.dec.refresh_from_db()
        self.assertEqual(self.dec.status, "awaiting_confirmation")
        RentPayment.objects.filter(pk=pay.pk).update(status="confirmed", reviewed_by=self.sara,
                                                     reviewed_at=timezone.now())
        self.dec.refresh_from_db()
        self.assertEqual(self.dec.status, "paid")

    def test_not_received_puts_month_back_to_due(self):
        pay = RentPayment.objects.create(tenancy=self.tenancy, installment=self.dec, submitted_by=self.bilal,
                                         method="cash", amount=55000, paid_on=date(2026, 12, 4))
        RentPayment.objects.filter(pk=pay.pk).update(status="rejected", reviewed_by=self.sara,
                                                     reviewed_at=timezone.now())
        self.dec.refresh_from_db()
        self.assertEqual(self.dec.status, "due")

    def test_rejects_rent_paid_by_non_tenant(self):
        self.assertRejected(lambda: RentPayment.objects.create(tenancy=self.tenancy, installment=self.dec,
                                                               submitted_by=self.usman, method="cash", amount=1,
                                                               paid_on=date(2026, 12, 4)))

    def test_rejects_cash_confirmed_by_non_landlord(self):
        pay = RentPayment.objects.create(tenancy=self.tenancy, installment=self.dec, submitted_by=self.bilal,
                                         method="cash", amount=55000, paid_on=date(2026, 12, 4))
        self.assertRejected(lambda: RentPayment.objects.filter(pk=pay.pk).update(
            status="confirmed", reviewed_by=self.bilal, reviewed_at=timezone.now()))

    def test_rejects_online_payment_without_receipt(self):
        self.assertRejected(lambda: RentPayment.objects.create(tenancy=self.tenancy, installment=self.dec,
                                                               submitted_by=self.bilal, method="online", amount=1,
                                                               paid_on=date(2026, 12, 4), status="confirmed"))

    # ---------- chat, notifications, requirements, users
    def test_message_updates_chat_and_rejects_outsider(self):
        Message.objects.create(conversation=self.chat, sender=self.ahmed, body="Is it available?")
        self.chat.refresh_from_db()
        self.assertIsNotNone(self.chat.last_message_at)
        self.assertRejected(lambda: Message.objects.create(conversation=self.chat, sender=self.usman, body="hi"))

    def test_rejects_chat_as_customer_on_own_listing(self):
        self.assertRejected(lambda: Conversation.objects.create(property=self.shop, landlord=self.sara, customer=self.sara))

    def test_rejects_rent_reminder_without_month(self):
        self.assertRejected(lambda: Notification.objects.create(user=self.bilal, actor=self.sara,
                                                                type="rent_reminder", title="Rent reminder"))

    def test_rejects_budget_min_above_max(self):
        self.assertRejected(lambda: Requirement.objects.create(user=self.sara, property_type_id="house",
                                                               budget_min=50000, budget_max=40000))

    def test_rejects_duplicate_email_any_case(self):
        self.assertRejected(lambda: User.objects.create_user("+923009999999", "SARA@Email.com", "Copy"))

    def test_rejects_bad_phone_format(self):
        self.assertRejected(lambda: User.objects.create_user("03001234567", "x@email.com", "X"))

    def test_rejects_deleting_listing_with_tenancy(self):
        self.assertRejected(lambda: Property.objects.filter(pk=self.house.pk).delete())
