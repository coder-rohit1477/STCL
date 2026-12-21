"""Django settings for the STCL backend.

Single settings module driven by environment variables so that local demo setup
stays a one-liner. Values are read from backend/api/.env (see .env.example).
"""

from __future__ import annotations

import json
import os
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BASE_DIR.parent.parent

# The API contract version has exactly one source of truth:
# packages/shared/domain.json, the same file core.domain reads for the enums.
# Reading it here instead of repeating the number keeps the OpenAPI schema and
# /api/v1/health/ from drifting apart — as a literal it stayed at Phase 0's
# 0.1.0 while the contract itself moved to 0.2.0 in Phase 5.
CONTRACT_VERSION: str = json.loads((REPO_ROOT / "packages" / "shared" / "domain.json").read_text())[
    "version"
]

load_dotenv(BASE_DIR / ".env")


def env(key: str, default: str | None = None) -> str:
    value = os.environ.get(key, default)
    if value is None:
        raise RuntimeError(
            f"Required environment variable {key!r} is not set. "
            f"Copy backend/api/.env.example to backend/api/.env."
        )
    return value


def env_bool(key: str, default: bool = False) -> bool:
    return env(key, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def env_list(key: str, default: str = "") -> list[str]:
    return [item.strip() for item in env(key, default).split(",") if item.strip()]


# ---------------------------------------------------------------- core
# Safe by default: DEBUG is off unless the environment turns it on. Local
# development gets DJANGO_DEBUG=True from .env.example, so nothing changes there.
_DEV_SECRET_KEY = "dev-only-insecure-key-change-me-before-any-real-deployment"
DEBUG = env_bool("DJANGO_DEBUG", False)
SECRET_KEY = env("DJANGO_SECRET_KEY", _DEV_SECRET_KEY)
if not DEBUG and SECRET_KEY == _DEV_SECRET_KEY:
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY must be set when DJANGO_DEBUG is off. For local "
        "development copy backend/api/.env.example to backend/api/.env."
    )

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,0.0.0.0")
# Render publishes the service's own hostname; trusting it means a deploy does
# not need its URL typed in by hand before the first request can succeed.
if _render_host := os.environ.get("RENDER_EXTERNAL_HOSTNAME"):
    ALLOWED_HOSTS.append(_render_host)

# Origins Django's own forms (django-admin) accept POSTs from, e.g.
# https://stcl-api.onrender.com. The JSON API uses JWTs and is unaffected.
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS", "")

INSTALLED_APPS = [
    # First: makes `runserver` serve the ASGI app, WebSockets included.
    "daphne",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # third party
    "rest_framework",
    "corsheaders",
    "drf_spectacular",
    "channels",
    # Records every refresh token issued, so one can be revoked (accounts/tokens.py).
    "rest_framework_simplejwt.token_blacklist",
    # STCL domain apps
    "core",
    "accounts",
    "fleet",
    "rides",
    "payments",
    "safety",
    "engagement",
    "commute",
    "console",
]

MIDDLEWARE = [
    # First, so the request id exists before anything can log and the access
    # line's timing covers the whole stack.
    "core.observability.RequestContextMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

# Production serves static files from the app server, straight after
# SecurityMiddleware. Development has runserver for that and no collected
# STATIC_ROOT, which WhiteNoise would warn about on every request.
if not DEBUG:
    MIDDLEWARE.insert(
        MIDDLEWARE.index("django.middleware.security.SecurityMiddleware") + 1,
        "whitenoise.middleware.WhiteNoiseMiddleware",
    )

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# Live tracking pushes "ride changed" between server processes over a channel
# layer. Redis in production (REDIS_URL); in memory otherwise, which only
# reaches sockets in the same process: fine for runserver and tests, and why
# docker-entrypoint.sh runs a single worker when REDIS_URL is unset.
REDIS_URL = os.environ.get("REDIS_URL", "").strip()

#: Seconds a Redis read may take. channels_redis waits for messages with a
#: blocking pop of 5 s, and redis-py 8's default socket timeout is also 5 s,
#: so with the defaults every idle socket died exactly when its wait ended.
#: Above the pop, but finite, so a dead Redis connection still errors.
REDIS_SOCKET_TIMEOUT = 30


def channel_layers(redis_url: str) -> dict:
    if not redis_url:
        return {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
    return {
        "default": {
            "BACKEND": "channels_redis.core.RedisChannelLayer",
            "CONFIG": {
                "hosts": [
                    {
                        "address": redis_url,
                        "socket_timeout": REDIS_SOCKET_TIMEOUT,
                        "socket_connect_timeout": 5,
                        "health_check_interval": 30,
                    }
                ]
            },
        }
    }


CHANNEL_LAYERS = channel_layers(REDIS_URL)
ASGI_APPLICATION = "config.asgi.application"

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
# A hosted database hands out one DATABASE_URL (Neon, Render, Heroku-style).
# Without one, the individual POSTGRES_* variables describe the local server.
if os.environ.get("DATABASE_URL"):
    DATABASES = {
        "default": dj_database_url.parse(
            os.environ["DATABASE_URL"], conn_max_age=60, conn_health_checks=True
        )
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env("POSTGRES_DB", "stcl_dev"),
            "USER": env("POSTGRES_USER", "stcl"),
            # No default: a password comes from .env, never from source. The
            # Docker and CI databases use trust auth and need none.
            "PASSWORD": env("POSTGRES_PASSWORD", ""),
            "HOST": env("POSTGRES_HOST", "localhost"),
            "PORT": env("POSTGRES_PORT", "5432"),
            "CONN_MAX_AGE": 60,
        }
    }

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ---------------------------------------------------------------- i18n / static
LANGUAGE_CODE = "en-in"
TIME_ZONE = env("DJANGO_TIME_ZONE", "Asia/Kolkata")
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "mediafiles"

# WhiteNoise serves django-admin's and Swagger UI's assets from the app server,
# compressed. Not the manifest variant: that one fails any request that renders
# a template before `collectstatic` has run, which includes the test suite.
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

# ---------------------------------------------------------------- transport security
# Only when DEBUG is off: the development server speaks plain HTTP. The hosting
# platform terminates TLS at its proxy and forwards the original scheme in
# X-Forwarded-Proto, which is the header trusted here.
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
    # The platform's health probe calls the container directly over HTTP; a
    # redirect there would read as an outage.
    SECURE_REDIRECT_EXEMPT = [r"^api/v1/health/$"]
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    # One hour to start: long enough to matter, short enough to back out of.
    SECURE_HSTS_SECONDS = int(env("DJANGO_SECURE_HSTS_SECONDS", "3600"))
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = "same-origin"


# ---------------------------------------------------------------- DRF / auth
def _seconds(key: str, default: int) -> int:
    raw = env(key, str(default)).strip()
    try:
        value = int(raw)
    except ValueError:
        raise ImproperlyConfigured(
            f"{key} must be a whole number of seconds, not {raw!r}."
        ) from None
    if value <= 0:
        raise ImproperlyConfigured(f"{key} must be positive, not {value}.")
    return value


# Token lifetimes. The defaults are simplejwt's own: a 5-minute access token,
# which the clients renew with a 1-day refresh token. Configurable so an
# operator can tune them, and so a local run can make the access token expire
# in seconds to watch the renewal happen. An access token outliving its refresh
# token makes no sense, so that is refused at start.
_JWT_ACCESS_SECONDS = _seconds("STCL_JWT_ACCESS_SECONDS", 5 * 60)
_JWT_REFRESH_SECONDS = _seconds("STCL_JWT_REFRESH_SECONDS", 24 * 60 * 60)
if _JWT_ACCESS_SECONDS >= _JWT_REFRESH_SECONDS:
    raise ImproperlyConfigured(
        "STCL_JWT_ACCESS_SECONDS must be shorter than STCL_JWT_REFRESH_SECONDS."
    )
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(seconds=_JWT_ACCESS_SECONDS),
    "REFRESH_TOKEN_LIFETIME": timedelta(seconds=_JWT_REFRESH_SECONDS),
    # Every refresh returns a new refresh token and retires the old one. The
    # refresh endpoint is our own (accounts/tokens.py), which adds reuse
    # detection; these flags say the same thing for anything else in simplejwt.
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
}

# A retired refresh token presented again within this many seconds of its
# rotation is a race (two tabs, a dropped response) and gets a fresh pair.
# Later than that, it is treated as stolen and every session is revoked.
STCL_JWT_REUSE_GRACE_SECONDS = _seconds("STCL_JWT_REUSE_GRACE_SECONDS", 30)


REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_RENDERER_CLASSES": ("rest_framework.renderers.JSONRenderer",),
    "TEST_REQUEST_DEFAULT_FORMAT": "json",
    "EXCEPTION_HANDLER": "core.exceptions.api_exception_handler",
    # How many proxies sit in front of the app. 0 means "use the connection's
    # own address and ignore X-Forwarded-For". Never None: DRF then trusts the
    # whole header, so a client could name a fresh IP on every request and walk
    # past every rate limit. Behind one proxy (Render's) this is 1.
    "NUM_PROXIES": int(env("STCL_NUM_PROXIES", "0")),
}

# ---------------------------------------------------------------- cache / rate limits
# In the database, so every gunicorn worker counts against the same totals
# without adding a Redis. The table comes from core's 0001 migration.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "stcl_cache",
    }
}

#: Per-scope limits, DRF syntax (count/second|minute|hour|day). Blank disables.
#: Sign-in is limited per client IP and per account; see core/throttling.py.
STCL_THROTTLE_RATES: dict[str, str | None] = {
    scope: env(f"STCL_THROTTLE_{scope.upper()}", default).strip() or None
    for scope, default in {
        "login_ip": "30/min",
        "login_account": "10/min",
        "register_ip": "10/hour",
        "token_refresh_ip": "60/min",
    }.items()
}

SPECTACULAR_SETTINGS = {
    "TITLE": "STCL API",
    "DESCRIPTION": "Student Commute and Logistics — backend API.",
    "VERSION": CONTRACT_VERSION,
    "SERVE_INCLUDE_SCHEMA": False,
}

# The browser apps' dev origins. Vite falls back to 5174 then 5175 when 5173 is
# already taken by another project, so all three are allowed by default — a port
# clash should not surface as an unexplained "cannot reach the backend" in the
# middle of a demo. 5180 is the Flutter app's web build (`make mobile-web`).
CORS_ALLOWED_ORIGINS = env_list(
    "DJANGO_CORS_ALLOWED_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174,http://localhost:5175,http://127.0.0.1:5175,http://localhost:5180,http://127.0.0.1:5180",
)

# ---------------------------------------------------------------- external services
# Phase 0: keys are optional. Each integration reports "demo mode" when unset so
# the prototype never fails to boot because a production credential is missing.
GOOGLE_MAPS_API_KEY = os.environ.get("GOOGLE_MAPS_API_KEY", "")
RAZORPAY_KEY_ID = os.environ.get("RAZORPAY_KEY_ID", "")
RAZORPAY_KEY_SECRET = os.environ.get("RAZORPAY_KEY_SECRET", "")
FCM_SERVER_KEY = os.environ.get("FCM_SERVER_KEY", "")

STCL_DEMO_MODE = env_bool("STCL_DEMO_MODE", True)

# Payments select their provider from the Razorpay keys above: a `rzp_test_` key
# uses Razorpay in test mode, anything absent falls back to the local sandbox
# provider. A live key is refused outright — see payments/providers/__init__.py.
# Set False in a test that needs to swap providers mid-run.
PAYMENTS_PROVIDER_CACHE = env_bool("PAYMENTS_PROVIDER_CACHE", True)

# ---------------------------------------------------------------- commute grouping
# How students are grouped into shared cabs. These are business thresholds, so
# they are configuration rather than constants buried in the algorithm — but the
# demo defaults below are the agreed ones and should not be changed casually.

#: Hard maximum distance between ANY two students sharing a cab. Complete
#: linkage, not a centroid radius: three students spread along a 7 km line all
#: sit within 3.5 km of their centre, and grouping them would be wrong.
STCL_CLUSTER_MAX_PAIRWISE_KM = Decimal(env("STCL_CLUSTER_MAX_PAIRWISE_KM", "6.0"))

#: Smallest group that may be given a cab. One, deliberately: no stakeholder
#: rule requires two students per cab, and refusing to serve a student because
#: nobody lives near them would be a rule invented by the implementation. A lone
#: student is served only from capacity left over after every larger group, so
#: this can never starve a full cab. Raise it to 2 for shared-cabs-only.
STCL_CLUSTER_MIN_SIZE = int(env("STCL_CLUSTER_MIN_SIZE", "1"))

#: Largest group that may be formed. Blank means "derive it from the fleet",
#: which is the sensible default: a group larger than the biggest cab can never
#: be served.
_cluster_max_size = env("STCL_CLUSTER_MAX_SIZE", "").strip()
STCL_CLUSTER_MAX_SIZE = int(_cluster_max_size) if _cluster_max_size else None

#: The campus every pickup route ends at, and the point pickup ordering measures
#: "furthest away" from. Matches the seeded campus geofence centre and the
#: coordinates seed_demo already uses. Held here rather than read from the
#: Geofence table so a pure calculation never depends on which row is active.
STCL_CAMPUS_LATITUDE = Decimal(env("STCL_CAMPUS_LATITUDE", "26.843100"))
STCL_CAMPUS_LONGITUDE = Decimal(env("STCL_CAMPUS_LONGITUDE", "75.565100"))

#: Named localities used to label a cluster, nearest centre wins. Empty means
#: clusters are numbered instead. Naming is cosmetic and never affects grouping.
#:
#: These are the Jaipur localities the demonstration roster is built around, so
#: a student's portal says "Vaishali Nagar" rather than "Cluster 03" and a
#: driver's cab is named after somewhere real. A deployment replaces them with
#: its own; `test_seed_demo_reset` asserts they still match the seeded
#: neighbourhoods, so the two cannot drift apart unnoticed.
STCL_PICKUP_LANDMARKS: list[dict] = [
    {"name": "Bhankrota", "latitude": "26.870000", "longitude": "75.670000"},
    {"name": "Vaishali Nagar", "latitude": "26.910325", "longitude": "75.741875"},
    {"name": "Malviya Nagar", "latitude": "26.853500", "longitude": "75.805000"},
    {"name": "Amer Road", "latitude": "26.985500", "longitude": "75.851300"},
    {"name": "Mansarovar", "latitude": "26.852143", "longitude": "75.754285"},
    {"name": "Jamdoli", "latitude": "26.865833", "longitude": "75.900833"},
    {"name": "Chomu", "latitude": "27.166000", "longitude": "75.722000"},
]

STCL_CLUSTER_ALGORITHM_VERSION = "v1"

# ---------------------------------------------------------------- monthly fee
# The commute fee is a **monthly** charge for a seat being available, not a
# tally of rides. That is why a few days off changes nothing, and why only a
# genuinely extended absence or a college-wide shutdown moves the figure.

#: What a student owes for a full month before any reduction. A student may
#: carry their own `base_monthly_fee`, which wins. Never derived from distance.
STCL_BASE_MONTHLY_FEE = Decimal(env("STCL_BASE_MONTHLY_FEE", "4000.00"))

#: Which days a student commutes when their profile does not say. Absence is
#: measured in these days, so this decides whether a week away counts as five
#: missed days or seven.
STCL_COMMUTE_WEEKDAYS = env_list("STCL_COMMUTE_WEEKDAYS", "MON,TUE,WED,THU,FRI")

#: Longest personal absence, in scheduled commute days, that still leaves the
#: fee untouched. More than this halves it.
STCL_FEE_EXTENDED_ABSENCE_DAYS = int(env("STCL_FEE_EXTENDED_ABSENCE_DAYS", "7"))

#: College shutdown, in calendar days within the month, beyond which the fee is
#: halved. Calendar days rather than commute days: a shutdown is a property of
#: the institution and must give every student the same answer.
STCL_FEE_COLLEGE_HOLIDAY_DAYS = int(env("STCL_FEE_COLLEGE_HOLIDAY_DAYS", "14"))

#: Whether a student with no cab seat is billed. Off by default: a fee is for a
#: service being provided, and the system should not charge a student it could
#: not seat.
STCL_BILL_UNASSIGNED_STUDENTS = env_bool("STCL_BILL_UNASSIGNED_STUDENTS", False)

# ---------------------------------------------------------------- logging
# JSON lines in production, for a log platform to index; readable text on a
# laptop. Every line carries the request id (core/observability.py).
LOG_FORMAT = env("DJANGO_LOG_FORMAT", "text" if DEBUG else "json").strip().lower()

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"request_id": {"()": "core.observability.RequestIDFilter"}},
    "formatters": {
        "json": {"()": "core.observability.JSONFormatter"},
        "text": {"format": "%(asctime)s %(levelname)-7s [%(request_id)s] %(name)s: %(message)s"},
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "filters": ["request_id"],
            "formatter": "json" if LOG_FORMAT == "json" else "text",
        }
    },
    "root": {"handlers": ["console"], "level": env("DJANGO_LOG_LEVEL", "INFO")},
}

# ---------------------------------------------------------------- error reporting
# Sentry, when a DSN is configured; otherwise nothing is sent anywhere, the
# same opt-in rule as every other integration. No personal data is attached:
# reports carry the request id, which leads to the matching log line.
SENTRY_DSN = os.environ.get("SENTRY_DSN", "")
if SENTRY_DSN:
    import sentry_sdk

    sentry_sdk.init(
        dsn=SENTRY_DSN,
        environment=env("SENTRY_ENVIRONMENT", "development" if DEBUG else "production"),
        release=os.environ.get("RENDER_GIT_COMMIT") or None,
        send_default_pii=False,
        traces_sample_rate=float(env("SENTRY_TRACES_SAMPLE_RATE", "0")),
    )
