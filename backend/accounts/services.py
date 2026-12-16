"""Account actions: sign up, log in with a code, tokens, profile changes.

Views stay thin and call these functions; every rule lives here once.
"""
from __future__ import annotations

from dataclasses import dataclass

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import exceptions
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from common.exceptions import Conflict
from common.images import reencode_picture

from . import otp
from .models import NotificationSettings, OtpChannel, OtpPurpose, User

AVATAR_MAX_SIDE = 512


@dataclass(frozen=True)
class LoginResult:
    user: User
    access: str
    refresh: str
    is_new_user: bool


def _live_users():
    return User.objects.filter(deleted_at__isnull=True)


def channel_for(destination: str) -> str:
    return OtpChannel.EMAIL if "@" in destination else OtpChannel.PHONE


# ---------------------------------------------------------------- tokens

def issue_tokens(user: User) -> tuple[str, str]:
    refresh = RefreshToken.for_user(user)
    return str(refresh.access_token), str(refresh)


def logout(user: User, refresh_token: str) -> None:
    try:
        token = RefreshToken(refresh_token)
    except TokenError:
        raise exceptions.ValidationError({"refresh": ["Token is invalid or expired."]})
    if token.get("user_id") != str(user.public_id):
        raise exceptions.ValidationError({"refresh": ["This token belongs to another account."]})
    token.blacklist()


# ---------------------------------------------------------------- sign up and log in

def signup(*, full_name: str, phone: str, email: str, ip: str | None) -> otp.OtpCode:
    """Create (or refresh) an unverified account and text a code to the phone."""
    with transaction.atomic():
        existing = _live_users().select_for_update().filter(phone=phone).first()
        if existing and existing.phone_verified_at:
            raise Conflict("An account with this phone number already exists. Log in instead.", code="account_exists")
        email_taken = _live_users().filter(email=email).exclude(pk=getattr(existing, "pk", None)).exists()
        if email_taken:
            raise Conflict("An account with this email already exists. Log in instead.", code="account_exists")
        try:
            if existing:  # unfinished sign-up: keep the row, update the details
                existing.full_name, existing.email = full_name, email
                existing.save(update_fields=["full_name", "email", "updated_at"])
                user = existing
            else:
                user = User.objects.create_user(phone=phone, email=email, full_name=full_name)
                NotificationSettings.objects.create(user=user)
        except IntegrityError:  # someone signed up with the same phone/email a moment ago
            raise Conflict("An account with these details already exists. Log in instead.", code="account_exists")
        return otp.issue_code(channel=OtpChannel.PHONE, destination=phone, purpose=OtpPurpose.SIGNUP, user=user, ip=ip)


def send_code(*, destination: str, purpose: str, ip: str | None) -> None:
    """Log in (or resend a sign-up code). Unknown destinations get the same reply but no code."""
    channel = channel_for(destination)
    lookup = {"email": destination} if channel == OtpChannel.EMAIL else {"phone": destination}
    users = _live_users().filter(is_active=True, **lookup)
    if purpose == OtpPurpose.LOGIN:
        user = users.filter(phone_verified_at__isnull=False).first()
    else:  # resend during sign-up: only for an unverified account, and only by phone
        user = users.filter(phone_verified_at__isnull=True).first() if channel == OtpChannel.PHONE else None
    if user:
        otp.issue_code(channel=channel, destination=destination, purpose=purpose, user=user, ip=ip)


def verify_login(*, destination: str, purpose: str, code: str) -> LoginResult:
    """Check the code and return tokens. Sign-up verification marks the phone as verified."""
    # verify_code runs in its own transaction on purpose: a wrong try must stay counted even though
    # it raises. Never wrap it in an outer atomic block, or the rollback would erase the count.
    used = otp.verify_code(destination=destination, purpose=purpose, code=code)
    with transaction.atomic():
        user = User.objects.select_for_update().filter(pk=used.user_id, deleted_at__isnull=True, is_active=True).first()
        if user is None:
            raise otp.InvalidCode()
        now = timezone.now()
        is_new = purpose == OtpPurpose.SIGNUP
        if is_new:
            user.phone_verified_at = now
        elif used.channel == OtpChannel.EMAIL and not user.email_verified_at:
            user.email_verified_at = now  # a login code by email proves the address
        user.last_login = now
        user.save(update_fields=["phone_verified_at", "email_verified_at", "last_login", "updated_at"])
    access, refresh = issue_tokens(user)
    return LoginResult(user=user, access=access, refresh=refresh, is_new_user=is_new)


# ---------------------------------------------------------------- profile

def start_contact_change(user: User, *, channel: str, value: str, ip: str | None) -> otp.OtpCode:
    field = "phone" if channel == OtpChannel.PHONE else "email"
    if getattr(user, field) == value:
        raise exceptions.ValidationError({field: [f"This is already your {field}."]})
    if _live_users().filter(**{field: value}).exclude(pk=user.pk).exists():
        raise Conflict(f"This {field} is used by another account.", code=f"{field}_taken")
    purpose = OtpPurpose.CHANGE_PHONE if channel == OtpChannel.PHONE else OtpPurpose.CHANGE_EMAIL
    return otp.issue_code(channel=channel, destination=value, purpose=purpose, user=user, ip=ip)


def confirm_contact_change(user: User, *, channel: str, value: str, code: str) -> User:
    field = "phone" if channel == OtpChannel.PHONE else "email"
    purpose = OtpPurpose.CHANGE_PHONE if channel == OtpChannel.PHONE else OtpPurpose.CHANGE_EMAIL
    used = otp.verify_code(destination=value, purpose=purpose, code=code)  # own transaction, see verify_login
    if used.user_id != user.pk:
        raise otp.InvalidCode()
    setattr(user, field, value)
    setattr(user, f"{field}_verified_at", timezone.now())
    try:
        with transaction.atomic():
            user.save(update_fields=[field, f"{field}_verified_at", "updated_at"])
    except IntegrityError:
        raise Conflict(f"This {field} is used by another account.", code=f"{field}_taken")
    return user


def set_avatar(user: User, upload) -> User:
    """Stores a re-encoded copy (no GPS data, random name, max 512 px); see common.images."""
    old_name = user.avatar.name if user.avatar else None
    clean = reencode_picture(upload, max_side=AVATAR_MAX_SIDE)
    user.avatar.save(clean.name, clean, save=False)
    user.save(update_fields=["avatar", "updated_at"])
    if old_name:
        storage = user.avatar.storage
        transaction.on_commit(lambda: storage.delete(old_name))
    return user


def remove_avatar(user: User) -> None:
    if user.avatar:
        name, storage = user.avatar.name, user.avatar.storage
        user.avatar = None
        user.save(update_fields=["avatar", "updated_at"])
        transaction.on_commit(lambda: storage.delete(name))
