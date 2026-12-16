import uuid

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from common.models import TimeStampedModel, in_choices


# ---------------------------------------------------------------- users

class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, phone, email, full_name, **extra):
        user = self.model(phone=phone, email=self.normalize_email(email).lower(), full_name=full_name, **extra)
        user.set_unusable_password()  # app users log in with OTP only
        user.save(using=self._db)
        return user

    def create_superuser(self, phone, email, full_name, password=None, **extra):
        user = self.model(phone=phone, email=self.normalize_email(email).lower(), full_name=full_name,
                          is_staff=True, is_superuser=True, **extra)
        user.set_password(password)  # staff log into the Django admin with a password
        user.save(using=self._db)
        return user


class User(AbstractBaseUser, PermissionsMixin, TimeStampedModel):
    """Screens: Sign up, Log in, Profile. One account can both list and rent."""

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    full_name = models.CharField(max_length=120)
    # NULL only after the account is deleted, which frees the number for a new sign-up.
    phone = models.CharField(max_length=16, unique=True, null=True, blank=True, help_text="E.164, e.g. +923001234567")
    email = models.EmailField(max_length=254, null=True, blank=True)
    avatar = models.ImageField(upload_to="avatars/", max_length=255, null=True, blank=True, db_column="avatar_key")
    phone_verified_at = models.DateTimeField(null=True, blank=True)
    email_verified_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = UserManager()

    USERNAME_FIELD = "phone"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["email", "full_name"]

    class Meta:
        db_table = "users"
        constraints = [
            models.UniqueConstraint(Lower("email"), name="users_email_lower_uniq"),
            models.CheckConstraint(condition=~Q(full_name=""), name="users_full_name_chk"),
            models.CheckConstraint(condition=Q(phone__isnull=True) | Q(phone__regex=r"^\+[1-9][0-9]{7,14}$"),
                                   name="users_phone_format_chk"),
            models.CheckConstraint(condition=Q(deleted_at__isnull=False) | (Q(phone__isnull=False) & Q(email__isnull=False)),
                                   name="users_contact_required_chk"),
            models.CheckConstraint(condition=Q(is_superuser=False) | Q(is_staff=True), name="users_superuser_is_staff_chk"),
            models.CheckConstraint(condition=Q(deleted_at__isnull=True) | Q(is_active=False), name="users_deleted_inactive_chk"),
        ]

    def __str__(self):
        return self.full_name

    def save(self, *args, **kwargs):
        if self.email:
            self.email = self.email.strip().lower()
        super().save(*args, **kwargs)


# ---------------------------------------------------------------- one-time codes

class OtpChannel(models.TextChoices):
    PHONE = "phone", "Phone"
    EMAIL = "email", "Email"


class OtpPurpose(models.TextChoices):
    SIGNUP = "signup", "Sign up"
    LOGIN = "login", "Log in"
    CHANGE_PHONE = "change_phone", "Change phone"
    CHANGE_EMAIL = "change_email", "Change email"


class OtpCode(models.Model):
    """Screens: Log in, Enter code, Profile → Change. Only a hash of the code is stored."""

    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.CASCADE, related_name="otp_codes")
    channel = models.CharField(max_length=5, choices=OtpChannel.choices)
    destination = models.CharField(max_length=254)
    purpose = models.CharField(max_length=15, choices=OtpPurpose.choices)
    code_hash = models.CharField(max_length=128)
    attempts = models.PositiveSmallIntegerField(default=0)
    request_ip = models.GenericIPAddressField(null=True, blank=True)
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "otp_codes"
        indexes = [
            models.Index(fields=["destination", "purpose", "-created_at"], name="otp_codes_lookup_idx"),
            models.Index(fields=["expires_at"], name="otp_codes_expiry_idx"),
        ]
        constraints = [
            in_choices("channel", OtpChannel, "otp_codes_channel_chk"),
            in_choices("purpose", OtpPurpose, "otp_codes_purpose_chk"),
            models.CheckConstraint(condition=Q(attempts__lte=5), name="otp_codes_attempts_chk"),
            models.CheckConstraint(condition=Q(purpose__in=["signup", "login"]) | Q(user__isnull=False),
                                   name="otp_codes_user_chk"),
        ]


# ---------------------------------------------------------------- settings and devices

class NotificationSettings(models.Model):
    """Profile → NOTIFICATIONS toggles (one row per user)."""

    user = models.OneToOneField(User, primary_key=True, on_delete=models.CASCADE, related_name="notification_settings")
    new_matches = models.BooleanField(default=True)
    messages = models.BooleanField(default=True)
    visits = models.BooleanField(default=True)
    rent_reminders = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "notification_settings"
        verbose_name_plural = "notification settings"


class DevicePlatform(models.TextChoices):
    ANDROID = "android", "Android"
    IOS = "ios", "iOS"
    WEB = "web", "Web"


class UserDevice(models.Model):
    """Push notification tokens (FCM)."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="devices")
    platform = models.CharField(max_length=7, choices=DevicePlatform.choices)
    push_token = models.CharField(max_length=255, unique=True)
    last_seen_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "user_devices"
        constraints = [in_choices("platform", DevicePlatform, "user_devices_platform_chk")]
