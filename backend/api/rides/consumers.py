"""The live tracking socket: `/api/v1/rides/<id>/track/live/`.

Protocol (JSON text frames):

1. The client connects, then sends `{"type": "auth", "token": "<access JWT>"}`
   within `AUTH_TIMEOUT` seconds. A browser cannot set an Authorization
   header on a WebSocket, and a token in the URL would land in proxy logs,
   so the token travels as the first message instead.
2. The server checks the token and the same access rule as
   `GET /rides/<id>/track/` (`rides.live.authorize`), then sends
   `{"type": "track", "track": {...}}`: the same snapshot the HTTP endpoint
   returns.
3. Every time the ride changes (a location ping, a state change), the server
   sends a fresh `track` message.
4. The client may send `{"type": "ping"}`; the server answers `{"type": "pong"}`.

Close codes: 4400 bad message, 4401 not authenticated or token expired (get
a fresh token and reconnect), 4403 not permitted, 4404 no such ride, 1000
the ride finished. Before closing for a reason, the server sends
`{"type": "error", "code": <close code>, "detail": "..."}`.

No Origin check: authority comes only from the bearer token in the first
message, never from ambient cookies, so a page on another site cannot ride
a user's session. The web app (another origin) and native apps (no origin)
are both legitimate callers.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.contrib.auth import get_user_model
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import AccessToken

from rides import live

logger = logging.getLogger("stcl.realtime")

AUTH_TIMEOUT = 10  # seconds to send the auth message after connecting
MAX_MESSAGE_BYTES = 4096

BAD_MESSAGE, UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, FINISHED = 4400, 4401, 4403, 4404, 1000


class _Refused(Exception):
    def __init__(self, code: int, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail


class RideTrackConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.public_id = self.scope["url_route"]["kwargs"]["public_id"]
        self.group = live.group_for(self.public_id)
        self.user = None
        self.joined = False
        self.timers: list[asyncio.Task] = []
        await self.accept()
        self.timers.append(asyncio.create_task(self._close_after(AUTH_TIMEOUT, "auth")))

    async def disconnect(self, code):
        for task in self.timers:
            task.cancel()
        if self.joined:
            await self.channel_layer.group_discard(self.group, self.channel_name)
        if self.user is not None:
            logger.info(
                "live track closed",
                extra={"ride": str(self.public_id), "user": self.user.pk, "code": code},
            )

    # ------------------------------------------------------------ inbound

    async def receive(self, text_data=None, bytes_data=None):
        if text_data is None or len(text_data) > MAX_MESSAGE_BYTES:
            return await self._refuse(BAD_MESSAGE, "Send one small JSON text message.")
        try:
            message = json.loads(text_data)
            kind = message["type"]
        except (ValueError, KeyError, TypeError):
            return await self._refuse(BAD_MESSAGE, "Messages are JSON objects with a type.")

        if kind == "ping":
            return await self._send({"type": "pong"})
        if kind != "auth" or self.user is not None:
            return await self._refuse(BAD_MESSAGE, "Authenticate once, first.")

        try:
            user, expires_at = await self._authenticate(message.get("token"))
            payload = await self._snapshot_for(user)
        except _Refused as refused:
            return await self._refuse(refused.code, refused.detail)

        self.user = user
        for task in self.timers:  # the auth deadline is met
            task.cancel()
        # An access token is short-lived. When it expires the socket closes
        # with 4401, and the client reconnects with a fresh one, so a revoked
        # or signed-out session cannot keep watching.
        self.timers = [
            asyncio.create_task(self._close_after(max(0, expires_at - time.time()), "expired"))
        ]
        await self.channel_layer.group_add(self.group, self.channel_name)
        self.joined = True
        logger.info("live track opened", extra={"ride": str(self.public_id), "user": user.pk})
        await self._send({"type": "track", "track": payload})
        await self._close_if_finished(payload)

    # ------------------------------------------------------------ outbound

    async def ride_changed(self, event):
        """The ride changed: rebuild, re-checking access, and push."""
        if self.user is None:
            return
        try:
            payload = await self._snapshot_for(self.user)
        except _Refused as refused:
            return await self._refuse(refused.code, refused.detail)
        await self._send({"type": "track", "track": payload})
        await self._close_if_finished(payload)

    # ------------------------------------------------------------ helpers

    async def _authenticate(self, token):
        if not isinstance(token, str) or not token:
            raise _Refused(UNAUTHENTICATED, "Send an access token.")
        try:
            access = AccessToken(token)
        except TokenError:
            raise _Refused(UNAUTHENTICATED, "The token is invalid or expired.") from None
        user = await self._active_user(access.get("user_id"))
        if user is None:
            raise _Refused(UNAUTHENTICATED, "The token is invalid or expired.")
        return user, float(access["exp"])

    @database_sync_to_async
    def _active_user(self, user_id):
        return get_user_model().objects.filter(pk=user_id, is_active=True).first()

    @database_sync_to_async
    def _snapshot_for(self, user):
        try:
            ride = live.load_ride(self.public_id)
            live.authorize(user, ride)
        except NotFound:
            raise _Refused(NOT_FOUND, "No such ride.") from None
        except PermissionDenied as denied:
            raise _Refused(FORBIDDEN, str(denied.detail)) from None
        return live.snapshot(ride)

    async def _close_if_finished(self, payload):
        if payload["state"] in ("COMPLETED", "CANCELLED"):
            await self.close(code=FINISHED)

    async def _close_after(self, seconds: float, why: str):
        await asyncio.sleep(seconds)
        if why == "auth":
            await self._refuse(UNAUTHENTICATED, "No auth message was sent in time.")
        else:
            await self._refuse(
                UNAUTHENTICATED, "The access token expired. Reconnect with a fresh one."
            )

    async def _refuse(self, code: int, detail: str):
        await self._send({"type": "error", "code": code, "detail": detail})
        await self.close(code=code)

    async def _send(self, message: dict):
        await self.send(text_data=json.dumps(message))
