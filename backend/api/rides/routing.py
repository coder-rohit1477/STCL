"""WebSocket routes. Under /api/v1/ like the HTTP API, so a client derives
the socket URL from its API base by swapping http(s) for ws(s)."""

from django.urls import path

from rides.consumers import RideTrackConsumer

websocket_urlpatterns = [
    path("api/v1/rides/<uuid:public_id>/track/live/", RideTrackConsumer.as_asgi()),
]
