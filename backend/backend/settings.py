"""Django settings for the Rent IO backend.

Secrets and per-machine values come from backend/.env (never commit that file).
Security settings switch on automatically when DJANGO_DEBUG=False.
"""
import os
from datetime import timedelta
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
DEBUG = os.getenv("DJANGO_DEBUG", "False") == "True"
# 10.0.2.2 is how the Android emulator reaches this PC; it is only a default while DEBUG is on.
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1, 192.168.100.112" + (",10.0.2.2" if DEBUG else ""))


# ---------------------------------------------------------------- apps

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    # third party
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "drf_spectacular",
    "django_filters",
    # Rent IO
    "accounts",
    "listings",
    "billing",
    "matching",
    "rentals",
    "communication",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "backend.urls"
WSGI_APPLICATION = "backend.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]


# ---------------------------------------------------------------- database

DATABASES = {
    "default": dj_database_url.config(
        default=os.environ["DATABASE_URL"],
        conn_max_age=60,
        conn_health_checks=True,
    )
}

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [  # only staff have passwords (Django admin)
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


# ---------------------------------------------------------------- language, time, files

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Karachi"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"
PRIVATE_MEDIA_ROOT = BASE_DIR / "private_media"   # rent receipts: never served publicly

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    "private": {"BACKEND": "django.core.files.storage.FileSystemStorage",
                "OPTIONS": {"location": PRIVATE_MEDIA_ROOT, "base_url": "/no-public-url/"}},
}

# Biggest request body Django will read: a 100 MB listing video + form fields.
DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024        # non-file fields
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024        # larger files stream to a temp file
DATA_UPLOAD_MAX_NUMBER_FIELDS = 200


# ---------------------------------------------------------------- cache (throttling, OTP rate limits)
# Local memory is fine on one machine. In production use Redis so limits hold across workers:
#   CACHE_URL=redis://localhost:6379/1  (and pip install redis)

if os.getenv("CACHE_URL"):
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": os.environ["CACHE_URL"]}}
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "rentio"}}


# ---------------------------------------------------------------- Django REST framework

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework_simplejwt.authentication.JWTAuthentication"],
    # Secure by default: every endpoint needs a login unless its view says AllowAny.
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"]
    + (["rest_framework.renderers.BrowsableAPIRenderer"] if DEBUG else []),
    "DEFAULT_PARSER_CLASSES": [
        "rest_framework.parsers.JSONParser",
        "rest_framework.parsers.MultiPartParser",
        "rest_framework.parsers.FormParser",
    ],
    "DEFAULT_PAGINATION_CLASS": "common.pagination.DefaultCursorPagination",
    "DEFAULT_FILTER_BACKENDS": ["django_filters.rest_framework.DjangoFilterBackend"],
    "PAGE_SIZE": 20,
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "120/minute",
        "user": "300/minute",
        "otp_send": "10/hour",       # per IP: sign-up, send code, change phone/email
        "otp_verify": "30/hour",     # per IP: entering codes
        "reveal_phone": "30/day",    # per user: "Show number" on listings
        "reports": "20/day",         # per user: reports
        "uploads": "120/hour",       # per user: photos, videos and receipts
        "messages": "60/minute",     # per user: chat messages
    },
    "EXCEPTION_HANDLER": "common.exceptions.api_exception_handler",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "COERCE_DECIMAL_TO_STRING": False,   # money as numbers: 38000.0
    "DATETIME_FORMAT": "iso-8601",
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=30),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": False,          # set by the OTP verify step instead
    "AUTH_HEADER_TYPES": ("Bearer",),
    "USER_ID_FIELD": "public_id",        # tokens carry the UUID, never the database id
    "USER_ID_CLAIM": "user_id",
    "SIGNING_KEY": os.getenv("JWT_SIGNING_KEY", SECRET_KEY),
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Rent IO API",
    "DESCRIPTION": "REST API for the Rent IO mobile app. All paths start with /api/v1/.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,     # correct upload forms in Swagger
    "SCHEMA_PATH_PREFIX": r"/api/v1",
    "ENUM_NAME_OVERRIDES": {
        "OtpPurposeEnum": "accounts.models.OtpPurpose",
        "LoginPurposeEnum": ["login", "signup"],
        "PropertyStatusEnum": "listings.models.PropertyStatus",
        "ReportStatusEnum": "listings.models.ReportStatus",
        "PaymentStatusEnum": "billing.models.PaymentStatus",
        "PaymentMethodEnum": "billing.models.PaymentMethod",
        "PlanKindEnum": "billing.models.PlanKind",
        "VisitStatusEnum": "rentals.models.VisitStatus",
        "TenancyStatusEnum": "rentals.models.TenancyStatus",
        "InstallmentStatusEnum": "rentals.models.InstallmentStatus",
        "RentPaymentStatusEnum": "rentals.models.RentPaymentStatus",
        "RentPaymentMethodEnum": "rentals.models.RentPaymentMethod",
        "RequirementStatusEnum": "matching.models.RequirementStatus",
        "NotificationTypeEnum": "communication.models.NotificationType",
    },
}


# ---------------------------------------------------------------- one-time codes

OTP = {
    "LENGTH": 6,
    "TTL_SECONDS": 5 * 60,               # a code works for 5 minutes
    "RESEND_SECONDS": 60,                # wait between codes to the same phone/email
    "MAX_PER_HOUR": 5,                   # codes per phone/email per hour
    "MAX_ATTEMPTS": 5,                   # wrong tries before the code dies
    # Where codes go. Console prints them in the runserver terminal (development only).
    # Swap for an SMS/email provider class later; it only needs a send(channel, destination, code, purpose) method.
    "SENDER": os.getenv("OTP_SENDER", "accounts.otp.ConsoleSender"),
}
PHONE_DEFAULT_REGION = "PK"


# ---------------------------------------------------------------- push notifications
# LogSender prints pushes in the runserver terminal. Switch to the Firebase (FCM) sender when the
# Flutter app has firebase_messaging and the Firebase project key is available.

PUSH = {"SENDER": os.getenv("PUSH_SENDER", "communication.push.LogSender" if DEBUG else "communication.push.NullSender")}


# ---------------------------------------------------------------- payments
# Which gateway handles each payment method. TestGateway works only with DJANGO_DEBUG=True;
# replace with JazzCash / Easypaisa / card gateway classes when the merchant accounts are ready.

PAYMENTS = {
    "GATEWAYS": {
        "jazzcash": os.getenv("GATEWAY_JAZZCASH", "billing.gateways.TestGateway"),
        "easypaisa": os.getenv("GATEWAY_EASYPAISA", "billing.gateways.TestGateway"),
        "card": os.getenv("GATEWAY_CARD", "billing.gateways.TestGateway"),
    },
    "TEST_GATEWAY_SECRET": os.getenv("TEST_GATEWAY_SECRET", "dev-only-test-gateway-secret"),
}              # "0300 1234567" is read as a Pakistani number


# ---------------------------------------------------------------- security

SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SECURE_REFERRER_POLICY = "same-origin"
SESSION_COOKIE_HTTPONLY = True
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True


# ---------------------------------------------------------------- logging

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"simple": {"format": "{asctime} {levelname} {name}: {message}", "style": "{"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "simple"}},
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {"django.db.backends": {"level": "WARNING"}},
}
