"""Phone and email helpers used by sign-up, login and profile."""
import phonenumbers
from django.conf import settings
from rest_framework import serializers


def normalize_phone(raw: str) -> str:
    """'0300 1234567', '+92 300-1234567', '923001234567' → '+923001234567'. Raises ValidationError."""
    try:
        number = phonenumbers.parse(str(raw).strip(), settings.PHONE_DEFAULT_REGION)
    except phonenumbers.NumberParseException:
        raise serializers.ValidationError("Enter a valid phone number.", code="invalid_phone")
    if not phonenumbers.is_valid_number(number):
        raise serializers.ValidationError("Enter a valid phone number.", code="invalid_phone")
    return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)


def normalize_email(raw: str) -> str:
    return str(raw).strip().lower()


def mask_destination(destination: str) -> str:
    """+923001234567 → +92300•••••67 ; sara@email.com → s•••@email.com (shown on the Enter code screen)."""
    if "@" in destination:
        name, domain = destination.split("@", 1)
        return f"{name[:1]}•••@{domain}"
    return f"{destination[:6]}{'•' * max(len(destination) - 8, 3)}{destination[-2:]}"


class PhoneField(serializers.CharField):
    """Accepts any common way of writing a phone number and returns it in E.164."""

    def __init__(self, **kwargs):
        kwargs.setdefault("max_length", 32)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        return normalize_phone(super().to_internal_value(data))


class LowercaseEmailField(serializers.EmailField):
    def to_internal_value(self, data):
        return normalize_email(super().to_internal_value(data))
