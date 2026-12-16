"""API tests for sign-up, login and profile.  Run:  python manage.py test accounts"""
import io
from datetime import timedelta

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework.test import APITestCase

from .models import OtpCode, User
from .otp import MemorySender

OTP_TEST = {"LENGTH": 6, "TTL_SECONDS": 300, "RESEND_SECONDS": 60, "MAX_PER_HOUR": 5, "MAX_ATTEMPTS": 5,
            "SENDER": "accounts.otp.MemorySender"}
PHONE = "+923001234567"


@override_settings(OTP=OTP_TEST)
class AccountsApiTest(APITestCase):
    def setUp(self):
        cache.clear()                 # reset per-IP throttles between tests
        MemorySender.outbox.clear()

    # ---------- helpers
    def last_code(self):
        return MemorySender.outbox[-1]["code"]

    def age_codes(self, seconds=61):
        """Pretend the last code was sent a while ago, so the 60-second wait has passed."""
        OtpCode.objects.update(created_at=timezone.now() - timedelta(seconds=seconds))

    def signup_and_verify(self, phone=PHONE, email="sara@email.com"):
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(reverse("auth-signup"), {"full_name": "Sara Khan", "phone": phone, "email": email})
        self.assertEqual(r.status_code, 202, r.data)
        r = self.client.post(reverse("auth-otp-verify"), {"destination": phone, "purpose": "signup", "code": self.last_code()})
        self.assertEqual(r.status_code, 200, r.data)
        return r.data

    def auth(self, tokens):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")

    # ---------- sign up
    def test_signup_accepts_local_format_and_returns_tokens(self):
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(reverse("auth-signup"), {"full_name": "  Sara   Khan ", "phone": "0300 1234567",
                                                          "email": "Sara@Email.com"})
        self.assertEqual(r.status_code, 202)
        self.assertEqual(r.data["destination"], "+92300•••••67")
        self.assertEqual(MemorySender.outbox[-1]["destination"], PHONE)
        tokens = self.client.post(reverse("auth-otp-verify"),
                                  {"destination": "03001234567", "purpose": "signup", "code": self.last_code()}).data
        self.assertTrue(tokens["is_new_user"])
        self.assertEqual(tokens["user"]["full_name"], "Sara Khan")
        self.assertEqual(tokens["user"]["email"], "sara@email.com")
        self.assertTrue(tokens["user"]["phone_verified"])
        self.assertTrue(User.objects.get(phone=PHONE).notification_settings.rent_reminders)

    def test_signup_with_existing_verified_phone_is_409(self):
        self.signup_and_verify()
        r = self.client.post(reverse("auth-signup"), {"full_name": "Xavier Khan", "phone": PHONE, "email": "new@email.com"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.data["error"]["code"], "account_exists")

    def test_signup_rejects_invalid_phone(self):
        r = self.client.post(reverse("auth-signup"), {"full_name": "Sara", "phone": "12345", "email": "s@e.com"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data["error"]["code"], "validation_error")
        self.assertIn("phone", r.data["error"]["fields"])

    # ---------- codes
    def test_wrong_codes_are_counted_and_lock_the_code(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("auth-signup"), {"full_name": "Sara Khan", "phone": PHONE, "email": "s@e.com"})
        good = self.last_code()
        wrong = "000000" if good != "000000" else "111111"
        for _ in range(5):
            r = self.client.post(reverse("auth-otp-verify"), {"destination": PHONE, "purpose": "signup", "code": wrong})
            self.assertEqual(r.data["error"]["code"], "invalid_code")
        self.assertEqual(OtpCode.objects.get().attempts, 5)
        r = self.client.post(reverse("auth-otp-verify"), {"destination": PHONE, "purpose": "signup", "code": good})
        self.assertEqual(r.status_code, 400, "the right code must not work after 5 wrong tries")

    def test_code_works_only_once_and_expires(self):
        self.signup_and_verify()
        r = self.client.post(reverse("auth-otp-verify"), {"destination": PHONE, "purpose": "signup", "code": self.last_code()})
        self.assertEqual(r.status_code, 400)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("auth-otp-send"), {"channel": "phone", "destination": PHONE, "purpose": "login"})
        OtpCode.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        r = self.client.post(reverse("auth-otp-verify"), {"destination": PHONE, "purpose": "login", "code": self.last_code()})
        self.assertEqual(r.status_code, 400)

    def test_resend_waits_60_seconds_and_old_code_dies(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("auth-signup"), {"full_name": "Sara Khan", "phone": PHONE, "email": "s@e.com"})
        first = self.last_code()
        r = self.client.post(reverse("auth-otp-send"), {"channel": "phone", "destination": PHONE, "purpose": "signup"})
        self.assertEqual(r.status_code, 429)
        self.assertIn("retry_after_seconds", r.data["error"])
        self.age_codes()
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(reverse("auth-otp-send"), {"channel": "phone", "destination": PHONE, "purpose": "signup"})
        self.assertEqual(r.status_code, 202)
        second = self.last_code()
        if first != second:
            r = self.client.post(reverse("auth-otp-verify"), {"destination": PHONE, "purpose": "signup", "code": first})
            self.assertEqual(r.status_code, 400)
        r = self.client.post(reverse("auth-otp-verify"), {"destination": PHONE, "purpose": "signup", "code": second})
        self.assertEqual(r.status_code, 200)

    def test_hourly_limit_per_phone(self):
        self.signup_and_verify()
        for _ in range(4):  # 1 sign-up code + 4 login codes = 5 in an hour
            self.age_codes()
            r = self.client.post(reverse("auth-otp-send"), {"channel": "phone", "destination": PHONE, "purpose": "login"})
            self.assertEqual(r.status_code, 202)
        OtpCode.objects.update(created_at=timezone.now() - timedelta(minutes=5))
        r = self.client.post(reverse("auth-otp-send"), {"channel": "phone", "destination": PHONE, "purpose": "login"})
        self.assertEqual(r.status_code, 429)

    # ---------- log in
    def test_login_by_phone_and_by_email(self):
        self.signup_and_verify()
        self.age_codes()
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("auth-otp-send"), {"channel": "email", "destination": "SARA@email.com", "purpose": "login"})
        self.assertEqual(MemorySender.outbox[-1]["channel"], "email")
        r = self.client.post(reverse("auth-otp-verify"), {"destination": "sara@email.com", "purpose": "login",
                                                          "code": self.last_code()})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.data["is_new_user"])
        self.assertTrue(r.data["user"]["email_verified"])

    def test_login_for_unknown_phone_looks_the_same_but_sends_nothing(self):
        r = self.client.post(reverse("auth-otp-send"), {"channel": "phone", "destination": "03219999999", "purpose": "login"})
        self.assertEqual(r.status_code, 202)
        self.assertEqual(MemorySender.outbox, [])
        self.assertFalse(OtpCode.objects.exists())

    def test_unverified_signup_cannot_log_in(self):
        self.client.post(reverse("auth-signup"), {"full_name": "Sara Khan", "phone": PHONE, "email": "s@e.com"})
        self.age_codes()
        MemorySender.outbox.clear()
        self.client.post(reverse("auth-otp-send"), {"channel": "phone", "destination": PHONE, "purpose": "login"})
        self.assertEqual(MemorySender.outbox, [])

    def test_ip_throttle_on_sending_codes(self):
        for i in range(10):
            self.client.post(reverse("auth-otp-send"), {"channel": "phone", "destination": f"0321555000{i}", "purpose": "login"})
        r = self.client.post(reverse("auth-otp-send"), {"channel": "phone", "destination": "03215550010", "purpose": "login"})
        self.assertEqual(r.status_code, 429)

    # ---------- tokens
    def test_refresh_rotates_and_logout_blacklists(self):
        tokens = self.signup_and_verify()
        r = self.client.post(reverse("auth-token-refresh"), {"refresh": tokens["refresh"]})
        self.assertEqual(r.status_code, 200)
        new_refresh = r.data["refresh"]
        r = self.client.post(reverse("auth-token-refresh"), {"refresh": tokens["refresh"]})
        self.assertEqual(r.status_code, 401, "a rotated refresh token must stop working")
        self.auth(tokens)
        self.assertEqual(self.client.post(reverse("auth-logout"), {"refresh": new_refresh}).status_code, 204)
        self.assertEqual(self.client.post(reverse("auth-token-refresh"), {"refresh": new_refresh}).status_code, 401)

    def test_token_contains_public_id_not_database_id(self):
        import base64, json
        tokens = self.signup_and_verify()
        payload = tokens["access"].split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        self.assertEqual(claims["user_id"], str(User.objects.get().public_id))

    def test_endpoints_need_login(self):
        r = self.client.get(reverse("me"))
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.data["error"]["code"], "not_authenticated")

    def test_deactivated_user_token_stops_working(self):
        tokens = self.signup_and_verify()
        User.objects.update(is_active=False)
        self.auth(tokens)
        self.assertEqual(self.client.get(reverse("me")).status_code, 401)

    # ---------- profile
    def test_me_get_and_patch_name_only(self):
        self.auth(self.signup_and_verify())
        r = self.client.patch(reverse("me"), {"full_name": "Sara A. Khan", "phone": "+923219999999"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["full_name"], "Sara A. Khan")
        self.assertEqual(r.data["phone"], PHONE, "phone changes only through the code flow")

    def test_change_phone_with_code(self):
        self.auth(self.signup_and_verify())
        new = "+923217654321"
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(reverse("me-phone-change"), {"phone": "0321 7654321"})
        self.assertEqual(r.status_code, 202)
        self.assertEqual(MemorySender.outbox[-1]["destination"], new)
        r = self.client.post(reverse("me-phone-verify"), {"phone": new, "code": self.last_code()})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["phone"], new)

    def test_change_to_phone_of_another_account_is_409(self):
        self.signup_and_verify(phone="+923217654321", email="ahmed@email.com")
        self.client.credentials()
        self.auth(self.signup_and_verify())
        r = self.client.post(reverse("me-phone-change"), {"phone": "+923217654321"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.data["error"]["code"], "phone_taken")

    def test_code_for_one_user_cannot_change_another_users_email(self):
        ahmed = self.signup_and_verify(phone="+923217654321", email="ahmed@email.com")
        sara = self.signup_and_verify()
        self.auth(ahmed)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("me-email-change"), {"email": "shared@email.com"})
        code = self.last_code()
        self.auth(sara)
        r = self.client.post(reverse("me-email-verify"), {"email": "shared@email.com", "code": code})
        self.assertEqual(r.status_code, 400)

    def test_avatar_is_reencoded_and_renamed(self):
        self.auth(self.signup_and_verify())
        img = io.BytesIO()
        Image.new("RGB", (1200, 800), "orange").save(img, format="JPEG")
        img.name = "my holiday photo.jpg"
        img.seek(0)
        with self.settings(MEDIA_ROOT=self._tmp_media()):
            r = self.client.put(reverse("me-avatar"), {"file": img}, format="multipart")
            self.assertEqual(r.status_code, 200, r.data)
            self.assertTrue(r.data["avatar_url"].endswith(".webp"))
            self.assertNotIn("holiday", r.data["avatar_url"])
            user = User.objects.get()
            with Image.open(user.avatar.path) as saved:
                self.assertLessEqual(max(saved.size), 512)
            self.assertEqual(self.client.delete(reverse("me-avatar")).status_code, 204)

    def test_avatar_rejects_non_image(self):
        self.auth(self.signup_and_verify())
        fake = io.BytesIO(b"<?php echo 'hi'; ?>")
        fake.name = "avatar.jpg"
        r = self.client.put(reverse("me-avatar"), {"file": fake}, format="multipart")
        self.assertEqual(r.status_code, 400)

    def test_notification_settings_and_devices(self):
        self.auth(self.signup_and_verify())
        r = self.client.patch(reverse("me-notification-settings"), {"rent_reminders": False}, format="json")
        self.assertEqual(r.data, {"new_matches": True, "messages": True, "visits": True, "rent_reminders": False})
        r = self.client.post(reverse("me-devices"), {"platform": "android", "push_token": "fcm:abc-123"})
        self.assertEqual(r.status_code, 200)
        r = self.client.delete(reverse("me-device-delete", args=["fcm:abc-123"]))
        self.assertEqual(r.status_code, 204)

    def _tmp_media(self):
        import tempfile
        path = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, path, True)
        return path
