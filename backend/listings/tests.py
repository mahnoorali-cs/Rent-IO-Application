"""API tests for locations, browsing, favourites, My properties and reports.

Run:  python manage.py test listings
"""
import io
import shutil
import tempfile
from datetime import timedelta

from django.core.cache import cache
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework.test import APITestCase

from accounts.models import User
from accounts.services import issue_tokens

from . import services
from .models import Area, City, Favourite, Property, PropertyMedia, PropertyReview, Report, Society

MEDIA_ROOT = tempfile.mkdtemp()


def photo_file(name="house.jpg", size=(1600, 1200), exif_gps=False):
    buffer = io.BytesIO()
    img = Image.new("RGB", size, "teal")
    exif = Image.Exif()
    if exif_gps:
        exif[0x8825] = {1: "N", 2: (31.0, 28.0, 0.0)}  # GPS block
    img.save(buffer, format="JPEG", exif=exif.tobytes())
    buffer.name = name
    buffer.seek(0)
    return buffer


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class ListingsApiTest(APITestCase):
    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)
        super().tearDownClass()

    @classmethod
    def setUpTestData(cls):
        now = timezone.now()
        cls.sara = User.objects.create_user("+923001234567", "sara@email.com", "Sara Khan", phone_verified_at=now)
        cls.ahmed = User.objects.create_user("+923217654321", "ahmed@email.com", "Ahmed Raza", phone_verified_at=now)
        cls.admin = User.objects.create_superuser("+923000000000", "admin@rent.io", "Admin", password="x" * 12)
        cls.lahore = City.objects.create(name="Lahore")
        cls.johar = Area.objects.create(city=cls.lahore, name="Johar Town")
        cls.gulberg = Area.objects.create(city=cls.lahore, name="Gulberg III")
        cls.block_j = Society.objects.create(area=cls.johar, name="Block J")

        def live(**kw):
            base = dict(owner=cls.ahmed, area=cls.johar, size_value=5, size_unit="marla", monthly_rent=38000,
                        status="approved", submitted_at=now, approved_at=now)
            base.update(kw)
            return Property.objects.create(**base)

        cls.house = live(property_type_id="house", rent_scope="portion", total_portions=2, total_storeys=2,
                         portion_position="lower", society=cls.block_j, bedrooms=3, bathrooms=2, show_phone=False,
                         description="Lower portion with separate gate.")
        cls.flat = live(property_type_id="flat", area=cls.gulberg, size_value=1100, size_unit="sqft", bedrooms=2,
                        monthly_rent=60000, floor_level=4, approved_at=now - timedelta(days=5))
        cls.kanal = live(property_type_id="house", rent_scope="whole", total_portions=1, total_storeys=2,
                         size_value=1, size_unit="kanal", bedrooms=5, monthly_rent=150000,
                         approved_at=now - timedelta(days=10))
        cls.shop = live(owner=cls.sara, property_type_id="shop", floor_level=0, area=cls.gulberg, size_value=400,
                        size_unit="sqft", monthly_rent=120000, boosted_until=now + timedelta(days=30),
                        approved_at=now - timedelta(days=20))
        cls.draft = Property.objects.create(owner=cls.ahmed, property_type_id="flat", status="draft")

    def setUp(self):
        cache.clear()

    def login(self, user):
        access, _ = issue_tokens(user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

    def ids(self, response):
        return [str(item["public_id"]) for item in response.data["results"]]

    # ================================================================ locations
    def test_location_search_and_pickers(self):
        r = self.client.get(reverse("location-search"), {"q": "joh"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data[0], {"type": "area", "id": self.johar.id, "name": "Johar Town", "label": "Johar Town, Lahore"})
        self.assertEqual(self.client.get(reverse("location-search"), {"q": "j"}).status_code, 400)
        self.assertEqual(len(self.client.get(reverse("city-areas", args=[self.lahore.id])).data), 2)
        self.assertEqual(self.client.get(reverse("area-societies", args=[self.johar.id])).data[0]["name"], "Block J")
        codes = [t["code"] for t in self.client.get(reverse("property-types")).data]
        self.assertEqual(codes, ["house", "hostel_room", "flat", "shop"])

    # ================================================================ Home feed, filters, sort
    def test_feed_shows_only_live_listings_boosted_first(self):
        r = self.client.get(reverse("property-list"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["count"], 4)
        self.assertEqual(self.ids(r)[0], str(self.shop.public_id), "boosted listing comes first")
        self.assertNotIn(str(self.draft.public_id), self.ids(r))
        card = next(c for c in r.data["results"] if c["public_id"] == str(self.house.public_id))
        self.assertEqual(card["title"], "5 Marla house · lower portion")
        self.assertEqual(card["area"], "Johar Town")
        self.assertIn("new", card["badges"])
        self.assertNotIn("phone", card)

    def test_filters(self):
        url = reverse("property-list")
        self.assertEqual(self.ids(self.client.get(url, {"type": "flat"})), [str(self.flat.public_id)])
        self.assertEqual(self.client.get(url, {"category": "commercial"}).data["count"], 1)
        self.assertEqual(self.client.get(url, {"area": self.johar.id}).data["count"], 2)
        self.assertEqual(self.client.get(url, {"rent_min": 30000, "rent_max": 70000}).data["count"], 2)
        self.assertEqual(self.client.get(url, {"bedrooms_min": 4}).data["count"], 1)
        self.assertEqual(self.client.get(url, {"q": "gulberg"}).data["count"], 2)
        self.assertEqual(self.client.get(url, {"society": self.block_j.id}).data["count"], 1)
        # 1 kanal = 20 marla: filtering 10-25 marla finds it, whatever unit it was posted in
        self.assertEqual(self.ids(self.client.get(url, {"size_min": 10, "size_max": 25})), [str(self.kanal.public_id)])
        self.assertEqual(self.client.get(url, {"size_min": 1000, "size_unit": "sqft", "size_max": 1200}).data["count"], 2)
        self.assertEqual(self.client.get(url, {"bedrooms": "lots"}).status_code, 400)

    def test_sort_keeps_boosted_first(self):
        ids = self.ids(self.client.get(reverse("property-list"), {"sort": "price_asc"}))
        self.assertEqual(ids, [str(p.public_id) for p in (self.shop, self.house, self.flat, self.kanal)])
        ids = self.ids(self.client.get(reverse("property-list"), {"sort": "size_desc"}))
        self.assertEqual(ids[1], str(self.kanal.public_id))

    def test_count_matches_filters(self):
        r = self.client.get(reverse("property-count"), {"type": "house"})
        self.assertEqual(r.data, {"count": 2})

    def test_feed_query_count_does_not_grow_with_listings(self):
        url = reverse("property-list")
        self.login(self.sara)
        with CaptureQueriesContext(connection) as few:
            self.client.get(url)
        for i in range(5):
            Property.objects.create(owner=self.ahmed, property_type_id="flat", area=self.johar, size_value=900,
                                    size_unit="sqft", monthly_rent=40000 + i, status="approved",
                                    submitted_at=timezone.now(), approved_at=timezone.now())
        with CaptureQueriesContext(connection) as many:
            r = self.client.get(url)
        self.assertEqual(r.data["count"], 9)
        self.assertEqual(len(few), len(many), "no N+1: same number of queries for 4 or 9 listings")

    # ================================================================ details, phone, favourites
    def test_detail_hides_phone_and_drafts(self):
        r = self.client.get(reverse("property-detail", args=[self.house.public_id]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["landlord"]["full_name"], "Ahmed Raza")
        self.assertFalse(r.data["landlord"]["phone_visible"])
        self.assertNotIn(self.ahmed.phone, str(r.data))
        self.assertEqual(self.client.get(reverse("property-detail", args=[self.draft.public_id])).status_code, 404)
        self.login(self.ahmed)
        self.assertEqual(self.client.get(reverse("property-detail", args=[self.draft.public_id])).status_code, 200)

    def test_reveal_phone(self):
        url = lambda p: reverse("property-reveal-phone", args=[p.public_id])
        self.assertEqual(self.client.post(url(self.flat)).status_code, 401)
        self.login(self.sara)
        self.assertEqual(self.client.post(url(self.flat)).data, {"phone": "+923217654321"})
        r = self.client.post(url(self.house))
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.data["error"]["code"], "phone_hidden")

    def test_favourites(self):
        self.login(self.sara)
        self.assertEqual(self.client.put(reverse("favourite", args=[self.house.public_id])).status_code, 204)
        self.assertEqual(self.client.put(reverse("favourite", args=[self.house.public_id])).status_code, 204)
        self.assertEqual(self.client.put(reverse("favourite", args=[self.draft.public_id])).status_code, 404)
        r = self.client.get(reverse("favourite-list"))
        self.assertEqual(self.ids(r), [str(self.house.public_id)])
        self.assertTrue(r.data["results"][0]["is_favourite"])
        self.client.delete(reverse("favourite", args=[self.house.public_id]))
        self.assertFalse(Favourite.objects.exists())

    # ================================================================ Post property wizard
    def test_post_property_wizard(self):
        self.login(self.sara)
        r = self.client.post(reverse("my-property-list"), {
            "property_type": "house", "rent_scope": "portion", "total_portions": 2, "total_storeys": 2,
            "portion_position": "upper",
            "status": "approved", "is_free_listing": True, "owner": self.ahmed.id,   # must be ignored
        }, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["status"], "draft")
        self.assertFalse(r.data["is_free_listing"])
        pid = r.data["public_id"]
        self.assertEqual(Property.objects.get(public_id=pid).owner, self.sara)

        r = self.client.patch(reverse("my-property-detail", args=[pid]), {
            "area_id": self.johar.id, "society_id": self.block_j.id, "address_line": "Street 12",
            "size_value": "5", "size_unit": "marla", "bedrooms": 3, "bathrooms": 2, "furnishing": "unfurnished",
            "has_parking": True}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["size_sqft"], 1125.0)

        r = self.client.patch(reverse("my-property-detail", args=[pid]), {"monthly_rent": 38000, "show_phone": False},
                              format="json")
        self.assertEqual(r.data["monthly_rent"], 38000.0)
        self.assertEqual(r.data["title"], "5 Marla house · upper portion")

        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(reverse("my-property-media", args=[pid]),
                                 {"media_type": "photo", "file": photo_file(exif_gps=True)}, format="multipart")
        self.assertEqual(r.status_code, 201, r.data)
        media = PropertyMedia.objects.get()
        self.assertTrue(media.file.name.endswith(".webp"))
        self.assertNotIn("house", media.file.name)
        with Image.open(media.file.path) as saved:
            self.assertEqual(len(saved.getexif()), 0, "GPS/EXIF must be stripped")
            self.assertLessEqual(max(saved.size), 2048)

    def test_type_rules(self):
        self.login(self.sara)
        url = reverse("my-property-list")
        self.assertEqual(self.client.post(url, {"property_type": "hostel_room"}, format="json").status_code, 400)
        r = self.client.post(url, {"property_type": "flat", "room_type": "single"}, format="json")
        self.assertIn("room_type", r.data["error"]["fields"])
        r = self.client.post(url, {"property_type": "shop"}, format="json")
        self.assertIn("floor_level", r.data["error"]["fields"])
        r = self.client.post(url, {"property_type": "hostel_room", "room_type": "shared", "hostel_for": "girls",
                                   "meals_included": True}, format="json")
        self.assertEqual(r.status_code, 201)
        r = self.client.patch(reverse("my-property-detail", args=[r.data["public_id"]]),
                              {"area_id": self.gulberg.id, "society_id": self.block_j.id}, format="json")
        self.assertIn("society_id", r.data["error"]["fields"])

    def test_other_peoples_listings_are_404(self):
        self.login(self.sara)
        url = reverse("my-property-detail", args=[self.house.public_id])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.patch(url, {"monthly_rent": 1}, format="json").status_code, 404)
        self.assertEqual(self.client.delete(url).status_code, 404)
        r = self.client.post(reverse("my-property-media", args=[self.house.public_id]),
                             {"media_type": "photo", "file": photo_file()}, format="multipart")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(Property.objects.get(pk=self.house.pk).monthly_rent, 38000)

    def test_editing_a_live_listing(self):
        self.login(self.ahmed)
        url = reverse("my-property-detail", args=[self.flat.public_id])
        self.assertEqual(self.client.patch(url, {"monthly_rent": 62000}, format="json").data["status"], "approved")
        self.assertEqual(self.client.patch(url, {"description": "New kitchen"}, format="json").data["status"],
                         "pending_review")

    def test_my_properties_list_and_delete(self):
        self.login(self.ahmed)
        r = self.client.get(reverse("my-property-list"))
        self.assertEqual(r.data["count"], 4)
        by_id = {item["public_id"]: item for item in r.data["results"]}
        self.assertEqual(by_id[str(self.draft.public_id)]["actions"], ["continue", "delete"])
        self.assertEqual(by_id[str(self.flat.public_id)]["actions"], ["boost", "visits", "mark_rented", "edit", "hide"])
        self.assertEqual(self.client.delete(reverse("my-property-detail", args=[self.draft.public_id])).status_code, 204)
        self.assertFalse(Property.objects.filter(pk=self.draft.pk).exists())
        self.client.delete(reverse("my-property-detail", args=[self.flat.public_id]))
        self.assertEqual(Property.objects.get(pk=self.flat.pk).status, "archived")
        Property.objects.filter(pk=self.kanal.pk).update(status="rented")
        r = self.client.delete(reverse("my-property-detail", args=[self.kanal.public_id]))
        self.assertEqual(r.status_code, 409)

    # ================================================================ photos and video
    def test_photo_limit_reorder_and_delete(self):
        self.login(self.ahmed)
        url = reverse("my-property-media", args=[self.draft.public_id])
        ids = []
        for i in range(10):
            r = self.client.post(url, {"media_type": "photo", "file": photo_file(size=(64, 64))}, format="multipart")
            self.assertEqual(r.status_code, 201, r.data)
            ids.append(r.data["id"])
        r = self.client.post(url, {"media_type": "photo", "file": photo_file(size=(64, 64))}, format="multipart")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.data["error"]["code"], "photo_limit")
        detail = lambda mid: reverse("my-property-media-detail", args=[self.draft.public_id, mid])
        self.assertEqual(self.client.patch(detail(ids[9]), {"sort_order": 0}, format="json").data["sort_order"], 0)
        order = list(PropertyMedia.objects.order_by("sort_order").values_list("id", flat=True))
        self.assertEqual(order, [ids[9]] + ids[:9])
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.delete(detail(ids[0])).status_code, 204)
        self.assertEqual(list(PropertyMedia.objects.order_by("sort_order").values_list("sort_order", flat=True)),
                         list(range(9)))

    def test_upload_rejects_fake_files(self):
        self.login(self.ahmed)
        url = reverse("my-property-media", args=[self.draft.public_id])
        fake = io.BytesIO(b"<script>alert(1)</script>" * 10)
        fake.name = "photo.jpg"
        self.assertEqual(self.client.post(url, {"media_type": "photo", "file": fake}, format="multipart").status_code, 400)
        fake.seek(0)
        fake.name = "tour.mp4"
        self.assertEqual(self.client.post(url, {"media_type": "video", "file": fake}, format="multipart").status_code, 400)
        mp4 = io.BytesIO(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 200)
        mp4.name = "tour.mp4"
        r = self.client.post(url, {"media_type": "video", "file": mp4}, format="multipart")
        self.assertEqual(r.status_code, 201, r.data)
        mp4.seek(0)
        self.assertEqual(self.client.post(url, {"media_type": "video", "file": mp4}, format="multipart").status_code, 409)

    # ================================================================ reports, admin decisions
    def test_reports(self):
        self.login(self.sara)
        r = self.client.post(reverse("report-create"), {"reason": "fake_listing", "details": "Photos copied",
                                                        "property_id": str(self.house.public_id)}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(Report.objects.get().property, self.house)
        r = self.client.post(reverse("report-create"), {"reason": "other", "property_id": str(self.shop.public_id)},
                             format="json")
        self.assertEqual(r.status_code, 400, "can't report your own listing")
        r = self.client.post(reverse("report-create"), {"reason": "other", "details": "App crashes"}, format="json")
        self.assertEqual(r.status_code, 201)

    def test_filter_by_typed_names(self):
        r = self.client.get(reverse("property-list"), {"city_name": "lahore", "area_name": "johar", "society_name": "block"})
        self.assertEqual(self.ids(r), [str(self.house.public_id)])

    def test_hide_and_show_again(self):
        self.login(self.ahmed)
        url = reverse("my-property-availability", args=[self.flat.public_id])
        r = self.client.post(url, {"available": False}, format="json")
        self.assertEqual((r.status_code, r.data["status"]), (200, "hidden"), r.data)
        self.assertNotIn(str(self.flat.public_id), self.ids(self.client.get(reverse("property-list"))))
        self.assertEqual(self.client.post(url, {"available": False}, format="json").status_code, 409)
        self.assertEqual(self.client.post(url, {"available": True}, format="json").data["status"], "approved")
        other = reverse("my-property-availability", args=[self.shop.public_id])
        self.assertEqual(self.client.post(other, {"available": False}, format="json").status_code, 404)

    def test_approve_and_reject_write_history(self):
        prop = Property.objects.create(owner=self.ahmed, property_type_id="flat", area=self.johar, size_value=900,
                                       size_unit="sqft", monthly_rent=40000, status="pending_review",
                                       submitted_at=timezone.now())
        services.reject_listing(prop, self.admin, "Photos are blurry.")
        prop.refresh_from_db()
        self.assertEqual((prop.status, prop.rejection_reason), ("rejected", "Photos are blurry."))
        services.approve_listing(prop, self.admin)
        prop.refresh_from_db()
        self.assertEqual(prop.status, "approved")
        self.assertIsNone(prop.rejection_reason)
        self.assertEqual(list(PropertyReview.objects.values_list("decision", flat=True).order_by("id")),
                         ["rejected", "approved"])
