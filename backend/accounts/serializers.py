from django.conf import settings
from rest_framework import serializers

from common.images import validate_picture
from common.phone import LowercaseEmailField, PhoneField, mask_destination, normalize_email, normalize_phone

from .models import DevicePlatform, NotificationSettings, OtpChannel, OtpPurpose, User, UserDevice

CODE_FIELD = dict(min_length=6, max_length=6, help_text="6-digit code")
AVATAR_MAX_BYTES = 5 * 1024 * 1024


def _code(value: str) -> str:
    if not value.isdigit():
        raise serializers.ValidationError("Enter the 6-digit code.")
    return value


# ---------------------------------------------------------------- responses

class UserSerializer(serializers.ModelSerializer):
    """GET/PATCH /me/ — only the name can be changed here."""

    avatar_url = serializers.SerializerMethodField()
    phone_verified = serializers.SerializerMethodField()
    email_verified = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["public_id", "full_name", "phone", "email", "avatar_url", "phone_verified", "email_verified",
                  "created_at"]
        read_only_fields = ["public_id", "phone", "email", "created_at"]

    def get_avatar_url(self, user) -> str | None:
        if not user.avatar:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(user.avatar.url) if request else user.avatar.url

    def get_phone_verified(self, user) -> bool:
        return user.phone_verified_at is not None

    def get_email_verified(self, user) -> bool:
        return user.email_verified_at is not None

    def validate_full_name(self, value):
        value = " ".join(value.split())
        if len(value) < 2:
            raise serializers.ValidationError("Enter your full name.")
        return value


class CodeSentSerializer(serializers.Serializer):
    channel = serializers.ChoiceField(choices=OtpChannel.choices)
    destination = serializers.CharField(help_text="Masked, e.g. +92300•••••67")
    purpose = serializers.ChoiceField(choices=OtpPurpose.choices)
    resend_after_seconds = serializers.IntegerField()
    expires_in_seconds = serializers.IntegerField()

    @classmethod
    def build(cls, *, channel: str, destination: str, purpose: str) -> dict:
        return {"channel": channel, "destination": mask_destination(destination), "purpose": purpose,
                "resend_after_seconds": settings.OTP["RESEND_SECONDS"],
                "expires_in_seconds": settings.OTP["TTL_SECONDS"]}


class AuthTokensSerializer(serializers.Serializer):
    access = serializers.CharField()
    refresh = serializers.CharField()
    is_new_user = serializers.BooleanField()
    user = UserSerializer()


# ---------------------------------------------------------------- sign up and log in

class SignupSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=120)
    phone = PhoneField()
    email = LowercaseEmailField(max_length=254)

    def validate_full_name(self, value):
        return UserSerializer().validate_full_name(value)


class SendCodeSerializer(serializers.Serializer):
    channel = serializers.ChoiceField(choices=OtpChannel.choices)
    destination = serializers.CharField(max_length=254, help_text="Phone (any format) or email")
    purpose = serializers.ChoiceField(choices=[OtpPurpose.LOGIN, OtpPurpose.SIGNUP], default=OtpPurpose.LOGIN)

    def validate(self, attrs):
        if attrs["channel"] == OtpChannel.EMAIL:
            attrs["destination"] = LowercaseEmailField().run_validation(attrs["destination"])
        else:
            attrs["destination"] = normalize_phone(attrs["destination"])
        return attrs


class VerifyCodeSerializer(serializers.Serializer):
    destination = serializers.CharField(max_length=254)
    purpose = serializers.ChoiceField(choices=[OtpPurpose.LOGIN, OtpPurpose.SIGNUP])
    code = serializers.CharField(**CODE_FIELD, validators=[_code])

    def validate_destination(self, value):
        return normalize_email(value) if "@" in value else normalize_phone(value)


class RefreshTokenSerializer(serializers.Serializer):
    refresh = serializers.CharField()


# ---------------------------------------------------------------- profile

class ChangePhoneSerializer(serializers.Serializer):
    phone = PhoneField()


class VerifyPhoneSerializer(ChangePhoneSerializer):
    code = serializers.CharField(**CODE_FIELD, validators=[_code])


class ChangeEmailSerializer(serializers.Serializer):
    email = LowercaseEmailField(max_length=254)


class VerifyEmailSerializer(ChangeEmailSerializer):
    code = serializers.CharField(**CODE_FIELD, validators=[_code])


class AvatarSerializer(serializers.Serializer):
    file = serializers.FileField(help_text="JPEG, PNG or WebP, up to 5 MB")

    def validate_file(self, upload):
        validate_picture(upload, max_bytes=AVATAR_MAX_BYTES)
        return upload


class NotificationSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationSettings
        fields = ["new_matches", "messages", "visits", "rent_reminders"]


class DeviceSerializer(serializers.ModelSerializer):
    platform = serializers.ChoiceField(choices=DevicePlatform.choices)

    class Meta:
        model = UserDevice
        fields = ["platform", "push_token"]
        extra_kwargs = {"push_token": {"validators": []}}  # upsert: an existing token moves to this user
