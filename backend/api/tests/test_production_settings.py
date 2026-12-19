"""Production settings: what the deployed process refuses and what it enforces.

Settings are evaluated once, at import, so each case runs a fresh interpreter
with its own environment. Variables are set explicitly, never inherited, because
load_dotenv() does not override a variable that is already present, so the
developer's backend/api/.env cannot leak into a case.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

API_DIR = Path(__file__).resolve().parent.parent
DEV_KEY = "dev-only-insecure-key-change-me-before-any-real-deployment"

PROBE = """
import json
import django
from django.conf import settings
django.setup()
db = settings.DATABASES["default"]
print(json.dumps({
    "debug": settings.DEBUG,
    "ssl_redirect": getattr(settings, "SECURE_SSL_REDIRECT", False),
    "redirect_exempt": getattr(settings, "SECURE_REDIRECT_EXEMPT", []),
    "hsts": getattr(settings, "SECURE_HSTS_SECONDS", 0),
    "secure_cookies": settings.SESSION_COOKIE_SECURE and settings.CSRF_COOKIE_SECURE,
    "proxy_header": getattr(settings, "SECURE_PROXY_SSL_HEADER", None),
    "allowed_hosts": settings.ALLOWED_HOSTS,
    "middleware": settings.MIDDLEWARE,
    "db": [db["NAME"], db["USER"], db["HOST"], str(db["PORT"])],
}))
"""


def _run(**overrides: str) -> subprocess.CompletedProcess:
    env = {
        "PATH": os.environ.get("PATH", ""),
        "DJANGO_SETTINGS_MODULE": "config.settings",
        **overrides,
    }
    return subprocess.run(
        [sys.executable, "-c", PROBE],
        cwd=API_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def _settings(**overrides: str) -> dict:
    result = _run(**overrides)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_production_refuses_the_development_secret_key():
    result = _run(DJANGO_DEBUG="False", DJANGO_SECRET_KEY=DEV_KEY)

    assert result.returncode != 0
    assert "DJANGO_SECRET_KEY must be set" in result.stderr


def test_production_enforces_https_but_not_on_the_health_probe():
    prod = _settings(DJANGO_DEBUG="False", DJANGO_SECRET_KEY="x" * 50)

    assert prod["debug"] is False
    assert prod["ssl_redirect"] is True
    assert prod["redirect_exempt"] == [r"^api/v1/health/$"]
    assert prod["hsts"] > 0
    assert prod["secure_cookies"] is True
    assert prod["proxy_header"] == ["HTTP_X_FORWARDED_PROTO", "https"]


def test_production_serves_static_files_right_after_security_middleware():
    middleware = _settings(DJANGO_DEBUG="False", DJANGO_SECRET_KEY="x" * 50)["middleware"]

    security = middleware.index("django.middleware.security.SecurityMiddleware")
    assert middleware[security + 1] == "whitenoise.middleware.WhiteNoiseMiddleware"


def test_development_keeps_plain_http():
    dev = _settings(DJANGO_DEBUG="True", DJANGO_SECRET_KEY=DEV_KEY)

    assert dev["debug"] is True
    assert dev["ssl_redirect"] is False
    assert dev["secure_cookies"] is False
    assert "whitenoise.middleware.WhiteNoiseMiddleware" not in dev["middleware"]


def test_database_url_wins_over_the_individual_variables():
    s = _settings(
        DJANGO_DEBUG="True",
        DJANGO_SECRET_KEY=DEV_KEY,
        DATABASE_URL="postgres://alice@db.example.com:6543/stcl_prod",
        POSTGRES_DB="ignored",
        POSTGRES_HOST="ignored",
    )

    assert s["db"] == ["stcl_prod", "alice", "db.example.com", "6543"]


def test_the_render_hostname_is_trusted_automatically():
    s = _settings(
        DJANGO_DEBUG="False",
        DJANGO_SECRET_KEY="x" * 50,
        RENDER_EXTERNAL_HOSTNAME="stcl-api.onrender.com",
    )

    assert "stcl-api.onrender.com" in s["allowed_hosts"]
