"""Chat, notifications and push.  Run:  python manage.py test communication"""
from datetime import date

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import NotificationSettings, User, UserDevice
from accounts.services import issue_tokens
from listings.models import Area, City, Property
from rentals.models import RentInstallment, Tenancy

from .models import Notification
from .notify import notify

SENT = []


class RecordingSender:
    def send(self, tokens, title, body, data):
        SENT.append({"tokens": tokens, "title": title, "type": data["type"]})
        return [t for t in tokens if t.startswith("dead")]


@override_settings(PUSH={"SENDER": "communication.tests.RecordingSender"})
class CommunicationApiTest(APITestCase):
    @classmethod
    def setUpTestData(cls):
        now = timezone.now()
        make = lambda phone, email, name: User.objects.create_user(phone, email, name, phone_verified_at=now)
        cls.ahmed = make("+923217654321", "ahmed@email.com", "Ahmed Raza")    # landlord
        cls.sara = make("+923001234567", "sara@email.com", "Sara Khan")       # customer
        cls.bilal = make("+923022222222", "bilal@email.com", "Bilal Ahmed")   # tenant
        cls.usman = make("+923033333333", "usman@email.com", "Usman Tariq")   # stranger
        area = Area.objects.create(city=City.objects.create(name="Lahore"), name="Johar Town")
        live = dict(owner=cls.ahmed, area=area, size_value=5, size_unit="marla", status="approved", submitted_at=now,
                    approved_at=now, property_type_id="house", rent_scope="whole", total_portions=1, total_storeys=2)
        cls.house = Property.objects.create(monthly_rent=38000, **live)
        cls.rented = Property.objects.create(monthly_rent=55000, **{**live, "status": "rented"})
        cls.tenancy = Tenancy.objects.create(property=cls.rented, landlord=cls.ahmed, tenant=cls.bilal,
                                             monthly_rent=55000, due_day=5, start_month=date(2026, 7, 1),
                                             end_month=date(2027, 6, 1))

    def setUp(self):
        cache.clear()
        SENT.clear()

    def login(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {issue_tokens(user)[0]}")

    def start(self, user, prop):
        self.login(user)
        return self.client.post(reverse("conversation-list"), {"property_id": str(prop.public_id)}, format="json")

    def send(self, user, cid, body):
        self.login(user)
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(reverse("conversation-messages", args=[cid]), {"body": body}, format="json")

    # ================================================================ chat
    def test_start_chat_once_and_not_on_own_listing(self):
        r = self.start(self.sara, self.house)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["other_party"]["role"], "landlord")
        self.assertEqual(self.start(self.sara, self.house).status_code, 200, "reopens the same chat")
        self.assertEqual(self.start(self.ahmed, self.house).status_code, 403)
        self.assertEqual(self.start(self.usman, self.rented).status_code, 404, "rented: only its tenant can chat")
        self.assertEqual(self.start(self.bilal, self.rented).status_code, 201)

    def test_messages_unread_and_roles(self):
        cid = self.start(self.sara, self.house).data["id"]
        self.send(self.sara, cid, "Salam, is the house still available?")
        r = self.send(self.ahmed, cid, "Yes, from January.")
        self.assertEqual((r.status_code, r.data["is_mine"]), (201, True))
        self.send(self.ahmed, cid, "Saturday 4 pm works.")

        self.login(self.sara)
        row = self.client.get(reverse("conversation-list")).data["results"][0]
        self.assertEqual((row["unread_count"], row["last_message"]["body"], row["last_message"]["is_mine"]),
                         (2, "Saturday 4 pm works.", False))
        msgs = self.client.get(reverse("conversation-messages", args=[cid])).data["results"]
        self.assertEqual([m["body"] for m in msgs][0], "Saturday 4 pm works.", "newest first")
        first_id = msgs[-1]["id"]
        newer = self.client.get(reverse("conversation-messages", args=[cid]), {"after": first_id}).data
        self.assertEqual([m["body"] for m in newer], ["Yes, from January.", "Saturday 4 pm works."])
        self.assertEqual(self.client.post(reverse("conversation-read", args=[cid])).status_code, 204)
        self.assertEqual(self.client.get(reverse("conversation-list")).data["results"][0]["unread_count"], 0)

        bilal_cid = self.start(self.bilal, self.rented).data["id"]
        self.send(self.bilal, bilal_cid, "December rent paid in cash.")
        self.login(self.ahmed)
        roles = {r["other_party"]["full_name"]: r["other_party"]["role"]
                 for r in self.client.get(reverse("conversation-list")).data["results"]}
        self.assertEqual(roles, {"Sara Khan": "customer", "Bilal Ahmed": "tenant"})

    def test_strangers_cannot_read_or_write(self):
        cid = self.start(self.sara, self.house).data["id"]
        self.login(self.usman)
        for response in (self.client.get(reverse("conversation-detail", args=[cid])),
                         self.client.get(reverse("conversation-messages", args=[cid])),
                         self.client.post(reverse("conversation-messages", args=[cid]), {"body": "hi"}, format="json")):
            self.assertEqual(response.status_code, 404)
        self.assertEqual(self.send(self.sara, cid, "   ").status_code, 400)

    def test_chat_notifications_collapse(self):
        cid = self.start(self.sara, self.house).data["id"]
        for text in ("one", "two", "three"):
            self.send(self.sara, cid, text)
        notes = Notification.objects.filter(user=self.ahmed, type="new_message")
        self.assertEqual(notes.count(), 1, "one unread notification per chat")
        self.assertEqual((notes.get().title, notes.get().body), ("Sara Khan", "three"))
        self.login(self.ahmed)
        self.client.post(reverse("conversation-read", args=[cid]))
        self.send(self.sara, cid, "four")
        self.assertEqual(notes.count(), 2, "after reading, the next message makes a new one")

    # ================================================================ push
    def test_push_respects_toggles_and_removes_dead_tokens(self):
        UserDevice.objects.create(user=self.ahmed, platform="android", push_token="live-1")
        UserDevice.objects.create(user=self.ahmed, platform="android", push_token="dead-2")
        cid = self.start(self.sara, self.house).data["id"]
        self.send(self.sara, cid, "hello")
        self.assertEqual(SENT[-1]["tokens"], ["live-1", "dead-2"])
        self.assertFalse(UserDevice.objects.filter(push_token="dead-2").exists(), "dead token removed")

        NotificationSettings.objects.create(user=self.ahmed, messages=False)
        SENT.clear()
        self.send(self.sara, cid, "again")
        self.assertEqual(SENT, [], "Messages toggle off: no push")
        self.assertEqual(Notification.objects.filter(user=self.ahmed).count(), 1, "still in the in-app list")

    # ================================================================ notifications
    def test_notification_list_targets_and_read(self):
        inst = RentInstallment.objects.create(tenancy=self.tenancy, period_month=date(2026, 12, 1),
                                              due_date=date(2026, 12, 5), amount_due=55000, status="due")
        notify(self.bilal, "rent_reminder", "Rent reminder", "December rent is due", actor=self.ahmed,
               property=self.rented, rent_installment=inst)
        notify(self.bilal, "new_match", "New exact match", "5 Marla house", property=self.house)
        self.login(self.bilal)
        self.assertEqual(self.client.get(reverse("notification-unread-count")).data, {"count": 2})
        items = self.client.get(reverse("notification-list")).data["results"]
        self.assertEqual(items[0]["target"], {"screen": "property_details", "property_id": str(self.house.public_id)})
        self.assertEqual(items[1]["target"], {"screen": "rent_record", "tenancy_id": self.tenancy.pk,
                                              "installment_id": inst.pk})
        self.assertEqual(items[1]["actor"]["full_name"], "Ahmed Raza")
        self.assertEqual(self.client.post(reverse("notification-read", args=[items[0]["id"]])).status_code, 204)
        self.assertEqual(self.client.get(reverse("notification-unread-count")).data, {"count": 1})
        self.client.post(reverse("notification-read-all"))
        self.assertEqual(self.client.get(reverse("notification-unread-count")).data, {"count": 0})
        self.login(self.usman)
        self.assertEqual(self.client.post(reverse("notification-read", args=[items[1]["id"]])).status_code, 404)
        self.assertEqual(self.client.get(reverse("notification-list")).data["results"], [])
