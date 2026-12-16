"""Matching rules and requirements API.  Run:  python manage.py test matching"""
from decimal import Decimal
from types import SimpleNamespace

from django.core.cache import cache
from django.test import SimpleTestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import User
from accounts.services import issue_tokens
from communication.models import Notification
from listings import services as listing_services
from listings.models import Area, City, Property

from .engine import evaluate
from .models import Requirement, RequirementMatch


def req(**kw):
    base = dict(property_type_id="house", budget_min=None, budget_max=None, size_min_sqft=None, size_max_sqft=None,
                bedrooms=None, bathrooms=None, portions=None, floor_level=None)
    return SimpleNamespace(**{**base, **kw})


def prop(**kw):
    base = dict(property_type_id="house", area_id=1, monthly_rent=Decimal("38000"), size_sqft=Decimal("1125"),
                bedrooms=3, bathrooms=2, total_portions=2, floor_level=None)
    return SimpleNamespace(**{**base, **kw})


class EngineTest(SimpleTestCase):
    def test_exact(self):
        m = evaluate(req(budget_min=30000, budget_max=40000, bedrooms=3, portions=2,
                         size_min_sqft=Decimal("1125"), size_max_sqft=Decimal("2250")), prop(), {1, 2})
        self.assertEqual((m.type, m.mismatches), ("exact", []))

    def test_hard_rules(self):
        self.assertIsNone(evaluate(req(property_type_id="flat"), prop(), set()))
        self.assertIsNone(evaluate(req(), prop(area_id=9), {1, 2}))
        self.assertEqual(evaluate(req(), prop(area_id=9), set()).type, "exact", "no areas chosen = anywhere")

    def test_rent(self):
        m = evaluate(req(budget_max=Decimal("36000")), prop(), set())
        self.assertEqual(m.type, "partial")
        self.assertEqual(m.mismatches[0]["label"], "Rent PKR 2,000 above your budget")
        self.assertIsNone(evaluate(req(budget_max=Decimal("30000")), prop(), set()), "27% over is no match")
        self.assertEqual(evaluate(req(budget_min=Decimal("50000")), prop(), set()).type, "exact", "cheaper is fine")

    def test_size_across_units(self):
        one_kanal = prop(size_sqft=Decimal("4500"))
        self.assertEqual(evaluate(req(size_min_sqft=Decimal("2250"), size_max_sqft=Decimal("4500")), one_kanal, set()).type,
                         "exact", "1 kanal fits a 10-20 marla requirement")
        m = evaluate(req(size_min_sqft=Decimal("1250")), prop(), set())
        self.assertEqual((m.type, m.mismatches[0]["direction"]), ("partial", "smaller"))
        self.assertIsNone(evaluate(req(size_min_sqft=Decimal("2000")), prop(), set()))

    def test_rooms(self):
        self.assertEqual(evaluate(req(bedrooms=4), prop(bedrooms=5), set()).type, "exact", "4 means 4+")
        self.assertEqual(evaluate(req(bedrooms=3), prop(bedrooms=2), set()).mismatches[0]["label"],
                         "2 bedrooms, you want 3")
        self.assertIsNone(evaluate(req(bedrooms=3), prop(bedrooms=1), set()))

    def test_too_many_reasons_is_no_match(self):
        r = req(budget_max=Decimal("36000"), bedrooms=4, portions=1)
        self.assertIsNone(evaluate(r, prop(), set()))


class RequirementsApiTest(APITestCase):
    @classmethod
    def setUpTestData(cls):
        now = timezone.now()
        cls.sara = User.objects.create_user("+923001234567", "sara@email.com", "Sara Khan", phone_verified_at=now)
        cls.ahmed = User.objects.create_user("+923217654321", "ahmed@email.com", "Ahmed Raza", phone_verified_at=now)
        cls.admin = User.objects.create_superuser("+923000000000", "admin@rent.io", "Admin", password="x" * 12)
        lahore = City.objects.create(name="Lahore")
        cls.johar = Area.objects.create(city=lahore, name="Johar Town")
        cls.wapda = Area.objects.create(city=lahore, name="Wapda Town")
        cls.gulberg = Area.objects.create(city=lahore, name="Gulberg")
        cls.house = cls.make_house(cls.johar, 38000)
        cls.pricey = cls.make_house(cls.wapda, 41000)                       # partial: PKR 1,000 over
        cls.elsewhere = cls.make_house(cls.gulberg, 35000)                  # wrong area
        cls.own = cls.make_house(cls.johar, 35000, owner=cls.sara)          # Sara's own listing

    @classmethod
    def make_house(cls, area, rent, owner=None, status="approved"):
        now = timezone.now()
        return Property.objects.create(owner=owner or cls.ahmed, property_type_id="house", rent_scope="whole",
                                       total_portions=2, total_storeys=2, area=area, size_value=5, size_unit="marla",
                                       bedrooms=3, bathrooms=2, monthly_rent=rent, status=status, submitted_at=now,
                                       approved_at=now if status == "approved" else None)

    def setUp(self):
        cache.clear()
        self.login(self.sara)

    def login(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {issue_tokens(user)[0]}")

    def create(self, **kw):
        body = {"property_type": "house", "area_ids": [self.johar.id, self.wapda.id], "size_min": 5, "size_max": 10,
                "size_unit": "marla", "portions": 2, "bedrooms": 3, "budget_min": 30000, "budget_max": 40000,
                "other_preferences": "Parking"}
        return self.client.post(reverse("requirement-list"), {**body, **kw}, format="json")

    def test_create_matches_at_once(self):
        r = self.create()
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["title"], "House, Johar Town, Wapda Town")
        self.assertEqual(r.data["match_counts"], {"exact": 1, "partial": 1}, "own listing and other areas excluded")
        r = self.client.get(reverse("requirement-matches", args=[r.data["id"]]))
        self.assertEqual([c["public_id"] for c in r.data["results"]], [str(self.house.public_id), str(self.pricey.public_id)])
        self.assertEqual(r.data["results"][1]["match"]["mismatches"][0]["label"], "Rent PKR 1,000 above your budget")

    def test_home_feed_and_suggested_show_matches(self):
        self.create()
        cards = {c["public_id"]: c for c in self.client.get(reverse("property-list")).data["results"]}
        self.assertIn("exact_match", cards[str(self.house.public_id)]["badges"])
        self.assertIn("partial_match", cards[str(self.pricey.public_id)]["badges"])
        suggested = [c["public_id"] for c in self.client.get(reverse("property-suggested")).data]
        self.assertEqual(suggested, [str(self.house.public_id), str(self.pricey.public_id)])

    def test_pause_and_resume(self):
        rid = self.create().data["id"]
        r = self.client.patch(reverse("requirement-detail", args=[rid]), {"status": "paused"}, format="json")
        self.assertEqual(r.data["match_counts"], {"exact": 0, "partial": 0})
        self.assertEqual(self.client.get(reverse("property-suggested")).data, [])
        r = self.client.patch(reverse("requirement-detail", args=[rid]), {"status": "active"}, format="json")
        self.assertEqual(r.data["match_counts"], {"exact": 1, "partial": 1})

    def test_edit_rematches(self):
        rid = self.create().data["id"]
        r = self.client.patch(reverse("requirement-detail", args=[rid]),
                              {"area_ids": [self.gulberg.id], "budget_max": 36000}, format="json")
        self.assertEqual(r.data["match_counts"], {"exact": 1, "partial": 0})
        self.assertEqual(r.data["title"], "House, Gulberg")

    def test_approval_notifies_once_per_person(self):
        self.create()
        self.create(area_ids=[])  # a second requirement that also matches
        new = self.make_house(self.johar, 39000, status="pending_review")
        listing_services.approve_listing(new, self.admin)
        self.assertEqual(RequirementMatch.objects.filter(property=new).count(), 2)
        notes = Notification.objects.filter(user=self.sara, type="new_match")
        self.assertEqual(notes.count(), 1, "one notification even with two matching requirements")
        self.assertEqual(notes.get().title, "New exact match")
        self.assertTrue(Notification.objects.filter(user=self.ahmed, type="listing_approved").exists())
        new.status = "pending_review"
        new.save()
        listing_services.approve_listing(new, self.admin)  # edited and approved again
        self.assertEqual(Notification.objects.filter(user=self.sara, type="new_match").count(), 1, "not told twice")

    def test_live_rent_change_rematches(self):
        rid = self.create().data["id"]
        self.login(self.ahmed)
        self.client.patch(reverse("my-property-detail", args=[self.house.public_id]), {"monthly_rent": 43000},
                          format="json")
        self.login(self.sara)
        self.assertEqual(self.client.get(reverse("requirement-detail", args=[rid])).data["match_counts"],
                         {"exact": 0, "partial": 2})

    def test_validation_limit_and_privacy(self):
        self.assertEqual(self.create(property_type="flat", portions=2).status_code, 400)
        self.assertEqual(self.create(budget_min=50000).status_code, 400)
        self.assertEqual(self.create(area_ids=[self.johar.id] * 11).status_code, 400)
        for _ in range(9):
            self.create()
        self.assertEqual(Requirement.objects.filter(user=self.sara).count(), 9)
        self.create()
        r = self.create()
        self.assertEqual((r.status_code, r.data["error"]["code"]), (409, "requirement_limit"))
        rid = Requirement.objects.filter(user=self.sara).first().pk
        self.login(self.ahmed)
        self.assertEqual(self.client.get(reverse("requirement-detail", args=[rid])).status_code, 404)
        self.assertEqual(self.client.get(reverse("requirement-matches", args=[rid])).status_code, 404)
        self.assertEqual(self.client.delete(reverse("requirement-detail", args=[rid])).status_code, 404)
