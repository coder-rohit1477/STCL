"""Announcing that a ride changed, to whoever is watching it live.

Kept apart from `rides.live` so `rides.services` can import it without a
cycle: services write, this announces, live reads.
"""

from __future__ import annotations

import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction

logger = logging.getLogger("stcl.realtime")

#: The message every watcher's consumer handles (`ride_changed`).
CHANGED = "ride.changed"


def group_for(public_id) -> str:
    """The channel-layer group that watchers of one ride join."""
    return f"ride.{public_id}"


def announce_changed(ride) -> None:
    """Tell everyone watching [ride] that it changed, once the write commits.

    After commit, so a watcher never reads a state that then rolls back, nor
    reads before the write lands. Best effort by design: if the channel layer
    is unreachable the write still succeeds, and watchers catch up on their
    safety-net poll. A broadcast must never fail a ride.
    """
    group = group_for(ride.public_id)
    transaction.on_commit(lambda: _send(group))


def _send(group: str) -> None:
    layer = get_channel_layer()
    if layer is None:
        return
    try:
        async_to_sync(layer.group_send)(group, {"type": CHANGED})
    except Exception:  # noqa: BLE001 — never fail the write over a broadcast
        logger.warning("realtime broadcast failed for %s", group, exc_info=True)
