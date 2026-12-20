"""Token lifetimes come from the environment, with simplejwt's defaults.

Settings are evaluated once per process, so each case runs in a fresh
interpreter, as `test_production_settings` does.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

API_DIR = Path(__file__).resolve().parent.parent

PROBE = """
import json
import django
from django.conf import settings
django.setup()
from rest_framework_simplejwt.settings import api_settings as jwt
print(json.dumps([
    jwt.ACCESS_TOKEN_LIFETIME.total_seconds(),
    jwt.REFRESH_TOKEN_LIFETIME.total_seconds(),
]))
"""


def _run(**overrides: str) -> subprocess.CompletedProcess:
    env = {
        "PATH": os.environ.get("PATH", ""),
        "DJANGO_SETTINGS_MODULE": "config.settings",
        "DJANGO_DEBUG": "True",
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


def _lifetimes(**overrides: str) -> list[float]:
    result = _run(**overrides)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_defaults_are_five_minutes_and_one_day():
    assert _lifetimes() == [300, 86400]


def test_lifetimes_follow_the_environment():
    assert _lifetimes(STCL_JWT_ACCESS_SECONDS="20", STCL_JWT_REFRESH_SECONDS="600") == [20, 600]


def test_a_non_number_is_refused_at_start():
    result = _run(STCL_JWT_ACCESS_SECONDS="five minutes")
    assert result.returncode != 0
    assert "STCL_JWT_ACCESS_SECONDS must be a whole number" in result.stderr


def test_zero_is_refused_at_start():
    result = _run(STCL_JWT_REFRESH_SECONDS="0")
    assert result.returncode != 0
    assert "must be positive" in result.stderr


def test_an_access_token_outliving_its_refresh_token_is_refused():
    result = _run(STCL_JWT_ACCESS_SECONDS="7200", STCL_JWT_REFRESH_SECONDS="3600")
    assert result.returncode != 0
    assert "must be shorter than STCL_JWT_REFRESH_SECONDS" in result.stderr
