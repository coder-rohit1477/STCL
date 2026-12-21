"""Foundation endpoints: health check and the shared domain contract."""

from __future__ import annotations

from django.conf import settings
from django.db import connection
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from core import domain


def _service_mode(key: str) -> str:
    """Report whether a third-party integration has real credentials.

    Phase 0 keeps every integration optional so the prototype always boots.
    """
    return "configured" if key else "demo"


class HealthView(APIView):
    """Liveness probe used by the setup scripts and the demo checklist."""

    permission_classes = [AllowAny]

    @extend_schema(
        summary="Service health",
        responses={200: dict, 503: dict},
    )
    def get(self, request):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
            database_ok = True
        except Exception:  # noqa: BLE001 - health check reports, never raises
            database_ok = False

        payload = {
            "status": "ok" if database_ok else "degraded",
            "database": "ok" if database_ok else "unreachable",
            "demo_mode": settings.STCL_DEMO_MODE,
            "contract_version": domain.contract()["version"],
            # How live tracking reaches sockets across processes. Reported, not
            # probed: if Redis is down, clients fall back to polling, so it does
            # not make the service unhealthy.
            "realtime": "redis" if settings.REDIS_URL else "in-memory",
            "integrations": {
                "maps": _service_mode(settings.GOOGLE_MAPS_API_KEY),
                "payments": _service_mode(settings.RAZORPAY_KEY_ID),
                "push": _service_mode(settings.FCM_SERVER_KEY),
            },
        }
        code = status.HTTP_200_OK if database_ok else status.HTTP_503_SERVICE_UNAVAILABLE
        return Response(payload, status=code)


class DomainContractView(APIView):
    """Serves the shared enum contract so clients can validate against the server."""

    permission_classes = [AllowAny]

    @extend_schema(summary="Shared domain contract", responses={200: dict})
    def get(self, request):
        return Response(domain.contract())
