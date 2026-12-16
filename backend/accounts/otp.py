"""One-time codes: create, deliver and check.

Security choices:
* codes come from `secrets` (cryptographically random), never `random`
* only an HMAC-SHA256 of the code is stored; comparison is constant-time
* limits per phone/email are counted in the database, so they hold across server processes:
  one code per RESEND_SECONDS, MAX_PER_HOUR per hour, MAX_ATTEMPTS wrong tries per code
* a PostgreSQL advisory lock serialises requests for the same phone/email, so two parallel
  requests cannot both slip past the limits
* every failure gives the same answer, so nobody can learn whether an account exists
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import connection, transaction
from django.utils import timezone
from django.utils.functional import cached_property
from django.utils.module_loading import import_string
from rest_framework import exceptions

from .models import OtpCode

logger = logging.getLogger(__name__)


class InvalidCode(exceptions.APIException):
    status_code = 400
    default_detail = "The code is wrong or has expired. Check it or ask for a new one."
    default_code = "invalid_code"


class _Config:
    @cached_property
    def values(self) -> dict:
        return settings.OTP

    def __getattr__(self, name):
        return self.values[name.upper()]


config = _Config()


# ---------------------------------------------------------------- delivery

class ConsoleSender:
    """Development only: prints the code in the runserver terminal."""

    def __init__(self):
        if not settings.DEBUG:
            raise ImproperlyConfigured("ConsoleSender prints codes to the log; set OTP_SENDER to a real SMS/email sender.")

    def send(self, channel: str, destination: str, code: str, purpose: str) -> None:
        logger.warning("OTP for %s (%s, %s): %s", destination, channel, purpose, code)


class MemorySender:
    """Tests only: keeps sent codes in a list, like Django's mail.outbox."""

    outbox: list[dict] = []

    def send(self, channel: str, destination: str, code: str, purpose: str) -> None:
        self.outbox.append({"channel": channel, "destination": destination, "code": code, "purpose": purpose})


def get_sender():
    return import_string(config.sender)()


# ---------------------------------------------------------------- helpers

def _hash(destination: str, purpose: str, code: str) -> str:
    message = f"{purpose}:{destination}:{code}".encode()
    return hmac.new(settings.SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()


def _lock(destination: str) -> None:
    """Transaction-scoped lock per phone/email (released automatically at commit/rollback)."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", [destination])


def _new_code() -> str:
    return f"{secrets.randbelow(10 ** config.length):0{config.length}d}"


# ---------------------------------------------------------------- public API

def issue_code(*, channel: str, destination: str, purpose: str, user=None, ip: str | None = None) -> OtpCode:
    """Create a code and send it after the transaction commits. Raises Throttled when limits are hit."""
    now = timezone.now()
    code = _new_code()
    with transaction.atomic():
        _lock(destination)
        recent = OtpCode.objects.filter(destination=destination, created_at__gte=now - timedelta(hours=1))

        last = recent.filter(purpose=purpose).order_by("-created_at").first()
        if last and (wait := config.resend_seconds - (now - last.created_at).total_seconds()) > 0:
            raise exceptions.Throttled(wait=wait, detail="Please wait before asking for another code.")

        times = list(recent.order_by("created_at").values_list("created_at", flat=True))
        if len(times) >= config.max_per_hour:
            wait = (times[0] + timedelta(hours=1) - now).total_seconds()
            raise exceptions.Throttled(wait=wait, detail="Too many codes requested. Try again later.")

        # Only the newest code for this destination and purpose can be used.
        OtpCode.objects.filter(destination=destination, purpose=purpose, consumed_at__isnull=True,
                               expires_at__gt=now).update(expires_at=now)
        otp = OtpCode.objects.create(
            user=user, channel=channel, destination=destination, purpose=purpose,
            code_hash=_hash(destination, purpose, code), request_ip=ip,
            expires_at=now + timedelta(seconds=config.ttl_seconds),
        )
        transaction.on_commit(lambda: get_sender().send(channel, destination, code, purpose))
    return otp


def verify_code(*, destination: str, purpose: str, code: str) -> OtpCode:
    """Return the matching code (now used up) or raise InvalidCode. Wrong tries are counted."""
    now = timezone.now()
    matched = None
    with transaction.atomic():
        otp = (OtpCode.objects.select_for_update()
               .filter(destination=destination, purpose=purpose, consumed_at__isnull=True, expires_at__gt=now)
               .order_by("-created_at").first())
        if otp and otp.attempts < config.max_attempts:
            if hmac.compare_digest(otp.code_hash, _hash(destination, purpose, code)):
                otp.consumed_at = now
                otp.save(update_fields=["consumed_at"])
                matched = otp
            else:
                otp.attempts += 1
                otp.save(update_fields=["attempts"])  # committed even though we raise below
    if matched is None:
        raise InvalidCode()
    return matched
