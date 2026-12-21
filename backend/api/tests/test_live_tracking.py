"""The live tracking socket: who may watch, what they receive, and when.

Each test drives the real ASGI application through Channels' communicator,
against the in-memory channel layer and a real database. Writes go through
the same services the HTTP API uses, so a push is proven to come from the
write path, not from a test helper.
"""

from __future__ import annotations

import time
from datetime import timedelta

import pytest
from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from channels.testing import WebsocketCommunicator
from django.db import transaction
from rest_framework_simplejwt.tokens import AccessToken

from config.asgi import application
from rides import consumers, live, services

# Real commits: a broadcast is sent on commit, and the consumer reads from its
# own thread. serialized_rollback, like the ratings concurrency test, so every
# transactional test hands the next one the same reference rows: without it,
# the flush after these tests re-creates content types and that test's restore
# then collides with them.
pytestmark = pytest.mark.django_db(transaction=True, serialized_rollback=True)


def path(ride) -> str:
    return f"/api/v1/rides/{ride.public_id}/track/live/"


def token(user, lifetime: timedelta | None = None) -> str:
    access = AccessToken.for_user(user)
    if lifetime is not None:
        access.set_exp(lifetime=lifetime)
    return str(access)


async def connected(ride, user, **token_kwargs):
    """A communicator that has authenticated and read the first snapshot."""
    comm = WebsocketCommunicator(application, path(ride))
    ok, _ = await comm.connect()
    assert ok
    await comm.send_json_to({"type": "auth", "token": token(user, **token_kwargs)})
    first = await comm.receive_json_from(timeout=3)
    return comm, first


async def refused(ride, user=None, *, message=None):
    """Connect, send one message, and return (error message, close code)."""
    comm = WebsocketCommunicator(application, path(ride))
    ok, _ = await comm.connect()
    assert ok
    if message is None:
        message = {"type": "auth", "token": token(user)}
    await comm.send_json_to(message)
    error = await comm.receive_json_from(timeout=3)
    closed = await comm.receive_output(timeout=3)
    await comm.disconnect()
    return error, closed.get("code")


def run(coro_fn):
    """Run an async scenario from a sync test (no pytest-asyncio needed).
    Accepts an async function, or a lambda returning a coroutine."""

    async def scenario():
        return await coro_fn()

    return async_to_sync(scenario)()


# ------------------------------------------------------------ who may watch


def test_the_student_gets_the_same_snapshot_as_the_http_endpoint(arriving_ride, student, api):
    http = api.login_as(student).get(f"/api/v1/rides/{arriving_ride.public_id}/track/").json()

    async def scenario():
        comm, first = await connected(arriving_ride, student)
        await comm.disconnect()
        return first

    first = run(scenario)
    assert first["type"] == "track"
    assert first["track"] == http


def test_the_driver_may_watch(arriving_ride, verified_online_driver):
    async def scenario():
        comm, first = await connected(arriving_ride, verified_online_driver)
        await comm.disconnect()
        return first

    assert run(scenario)["track"]["state"] == "DRIVER_ARRIVING"


def test_a_guardian_with_live_location_may_watch(arriving_ride, guardian_link, guardian_user):
    async def scenario():
        comm, first = await connected(arriving_ride, guardian_user)
        await comm.disconnect()
        return first

    assert run(scenario)["type"] == "track"


def test_a_guardian_without_live_location_is_refused(arriving_ride, guardian_link, guardian_user):
    guardian_link.can_view_live_location = False
    guardian_link.save()
    error, code = run(lambda: refused(arriving_ride, guardian_user))
    assert code == 4403
    assert error["code"] == 4403


def test_an_unauthorised_guardian_link_confers_nothing(
    arriving_ride, unauthorised_guardian_link, other_guardian_user
):
    _, code = run(lambda: refused(arriving_ride, other_guardian_user))
    assert code == 4404


def test_another_student_and_another_driver_get_not_found(
    arriving_ride, other_student, second_driver
):
    assert run(lambda: refused(arriving_ride, other_student))[1] == 4404
    assert run(lambda: refused(arriving_ride, second_driver))[1] == 4404


def test_an_admin_gets_not_found(arriving_ride, admin_user):
    assert run(lambda: refused(arriving_ride, admin_user))[1] == 4404


def test_a_bad_token_is_refused(arriving_ride):
    error, code = run(lambda: refused(arriving_ride, message={"type": "auth", "token": "nope"}))
    assert code == 4401
    assert "invalid or expired" in error["detail"]


def test_a_deactivated_user_is_refused(arriving_ride, student):
    good = token(student)
    student.is_active = False
    student.save()
    _, code = run(lambda: refused(arriving_ride, message={"type": "auth", "token": good}))
    assert code == 4401


def test_silence_after_connecting_is_closed(arriving_ride, monkeypatch):
    monkeypatch.setattr(consumers, "AUTH_TIMEOUT", 0.2)

    async def scenario():
        comm = WebsocketCommunicator(application, path(arriving_ride))
        await comm.connect()
        error = await comm.receive_json_from(timeout=3)
        closed = await comm.receive_output(timeout=3)
        return error, closed["code"]

    error, code = run(scenario)
    assert code == 4401
    assert "in time" in error["detail"]


@pytest.mark.parametrize(
    "message",
    ["not json", '{"no": "type"}', '{"type": "track"}', "[1, 2]"],
)
def test_a_malformed_first_message_is_refused(arriving_ride, message):
    async def scenario():
        comm = WebsocketCommunicator(application, path(arriving_ride))
        await comm.connect()
        await comm.send_to(text_data=message)
        await comm.receive_json_from(timeout=3)
        return (await comm.receive_output(timeout=3))["code"]

    assert run(scenario) == 4400


def test_an_oversized_message_is_refused(arriving_ride, student):
    big = {"type": "auth", "token": "x" * 10_000}
    assert run(lambda: refused(arriving_ride, message=big))[1] == 4400


def test_authenticating_twice_is_refused(arriving_ride, student):
    async def scenario():
        comm, _ = await connected(arriving_ride, student)
        await comm.send_json_to({"type": "auth", "token": token(student)})
        await comm.receive_json_from(timeout=3)
        return (await comm.receive_output(timeout=3))["code"]

    assert run(scenario) == 4400


def test_ping_is_answered(arriving_ride, student):
    async def scenario():
        comm, _ = await connected(arriving_ride, student)
        await comm.send_json_to({"type": "ping"})
        reply = await comm.receive_json_from(timeout=3)
        await comm.disconnect()
        return reply

    assert run(scenario) == {"type": "pong"}


# ------------------------------------------------------------ what is pushed


def test_a_location_ping_is_pushed(arriving_ride, student, verified_online_driver):
    driver = verified_online_driver.driver_profile

    async def scenario():
        comm, first = await connected(arriving_ride, student)
        assert first["track"]["latest"] is None
        await database_sync_to_async(services.simulate_next_location)(
            ride_id=arriving_ride.pk, driver=driver
        )
        pushed = await comm.receive_json_from(timeout=3)
        await comm.disconnect()
        return pushed

    pushed = run(scenario)
    assert pushed["type"] == "track"
    assert pushed["track"]["latest"] is not None
    assert len(pushed["track"]["trail"]) == 1


def test_a_real_device_ping_is_pushed_too(arriving_ride, student, verified_online_driver):
    driver = verified_online_driver.driver_profile

    async def scenario():
        comm, _ = await connected(arriving_ride, student)
        await database_sync_to_async(services.record_location)(
            ride_id=arriving_ride.pk, driver=driver, latitude="26.85", longitude="75.57"
        )
        pushed = await comm.receive_json_from(timeout=3)
        await comm.disconnect()
        return pushed

    assert run(scenario)["track"]["latest"]["latitude"].startswith("26.85")


def test_state_changes_are_pushed_and_completion_closes(
    arriving_ride, student, verified_online_driver
):
    driver = verified_online_driver.driver_profile

    async def scenario():
        comm, _ = await connected(arriving_ride, student)
        await database_sync_to_async(services.mark_arrived)(ride_id=arriving_ride.pk, driver=driver)
        arrived = await comm.receive_json_from(timeout=3)
        await database_sync_to_async(services.start_trip)(ride_id=arriving_ride.pk, driver=driver)
        started = await comm.receive_json_from(timeout=3)
        await database_sync_to_async(services.complete_trip)(
            ride_id=arriving_ride.pk, driver=driver
        )
        done = await comm.receive_json_from(timeout=3)
        closed = await comm.receive_output(timeout=3)
        return arrived, started, done, closed["code"]

    arrived, started, done, code = run(scenario)
    assert arrived["track"]["has_arrived"] is True
    assert started["track"]["state"] == "IN_PROGRESS"
    assert done["track"]["state"] == "COMPLETED"
    assert code == 1000


def test_a_cancellation_is_pushed_and_closes(accepted_ride, student):
    async def scenario():
        comm, _ = await connected(accepted_ride, student)
        await database_sync_to_async(services.cancel_ride)(
            ride_id=accepted_ride.pk, actor=student, reason="Plans changed"
        )
        pushed = await comm.receive_json_from(timeout=3)
        closed = await comm.receive_output(timeout=3)
        return pushed, closed["code"]

    pushed, code = run(scenario)
    assert pushed["track"]["state"] == "CANCELLED"
    assert code == 1000


def test_a_finished_ride_sends_one_snapshot_and_closes(completed_ride, student):
    async def scenario():
        comm, first = await connected(completed_ride, student)
        closed = await comm.receive_output(timeout=3)
        return first, closed["code"]

    first, code = run(scenario)
    assert first["track"]["state"] == "COMPLETED"
    assert code == 1000


def test_watchers_of_another_ride_hear_nothing(
    arriving_ride, student, verified_online_driver, other_student
):
    """Pushes are per ride: a change to one ride reaches only its watchers."""
    from rides.models import Ride

    driver = verified_online_driver.driver_profile
    other = Ride.objects.create(
        student=other_student.student_profile,
        pickup_address="A",
        pickup_latitude=arriving_ride.pickup_latitude,
        pickup_longitude=arriving_ride.pickup_longitude,
        dropoff_address="B",
        dropoff_latitude=arriving_ride.dropoff_latitude,
        dropoff_longitude=arriving_ride.dropoff_longitude,
    )
    assert other.public_id != arriving_ride.public_id

    async def scenario():
        comm, _ = await connected(arriving_ride, student)
        await database_sync_to_async(lambda: live_announce(other))()
        heard = await comm.receive_nothing(timeout=0.5)
        await database_sync_to_async(services.simulate_next_location)(
            ride_id=arriving_ride.pk, driver=driver
        )
        pushed = await comm.receive_json_from(timeout=3)
        await comm.disconnect()
        return heard, pushed

    heard, pushed = run(scenario)
    assert heard is True
    assert pushed["type"] == "track"


def live_announce(ride):
    from rides import broadcast

    broadcast.announce_changed(ride)


def test_a_rolled_back_write_announces_nothing(arriving_ride, student, verified_online_driver):
    driver = verified_online_driver.driver_profile

    def write_then_roll_back():
        with pytest.raises(RuntimeError), transaction.atomic():
            services.simulate_next_location(ride_id=arriving_ride.pk, driver=driver)
            raise RuntimeError("roll back")

    async def scenario():
        comm, _ = await connected(arriving_ride, student)
        await database_sync_to_async(write_then_roll_back)()
        heard = await comm.receive_nothing(timeout=0.5)
        await comm.disconnect()
        return heard

    assert run(scenario) is True


def test_revoking_live_location_mid_ride_stops_the_feed(
    arriving_ride, guardian_link, guardian_user, verified_online_driver
):
    driver = verified_online_driver.driver_profile

    def revoke():
        guardian_link.can_view_live_location = False
        guardian_link.save()

    async def scenario():
        comm, _ = await connected(arriving_ride, guardian_user)
        await database_sync_to_async(revoke)()
        await database_sync_to_async(services.simulate_next_location)(
            ride_id=arriving_ride.pk, driver=driver
        )
        error = await comm.receive_json_from(timeout=3)
        closed = await comm.receive_output(timeout=3)
        return error, closed["code"]

    error, code = run(scenario)
    assert error["type"] == "error"
    assert "latest" not in error, "no location may follow a revocation"
    assert code == 4403


def test_an_expiring_token_closes_the_socket(arriving_ride, student):
    async def scenario():
        comm, _ = await connected(arriving_ride, student, lifetime=timedelta(seconds=1))
        started = time.monotonic()
        error = await comm.receive_json_from(timeout=5)
        closed = await comm.receive_output(timeout=3)
        return error, closed["code"], time.monotonic() - started

    error, code, waited = run(scenario)
    assert code == 4401
    assert "expired" in error["detail"]
    assert waited < 4


def test_a_broken_channel_layer_never_fails_the_write(
    arriving_ride, verified_online_driver, monkeypatch, caplog
):
    from channels.layers import get_channel_layer

    async def broken(*args, **kwargs):
        raise ConnectionError("redis is down")

    monkeypatch.setattr(get_channel_layer(), "group_send", broken)
    ping = services.simulate_next_location(
        ride_id=arriving_ride.pk, driver=verified_online_driver.driver_profile
    )
    assert ping.pk is not None
    assert "realtime broadcast failed" in caplog.text


def test_the_http_endpoint_and_the_socket_share_one_access_rule():
    assert live.authorize.__module__ == "rides.live"
    from rides import views

    assert views.live is live


# ------------------------------------------------------------ configuration


def test_redis_reads_outlast_the_channel_layers_blocking_wait():
    """Regression: with redis-py 8's 5 s default socket timeout and
    channels_redis's 5 s blocking pop, every idle socket crashed after 5 s."""
    from channels_redis.core import RedisChannelLayer

    from config import settings as config

    host = config.channel_layers("redis://redis:6379/0")["default"]["CONFIG"]["hosts"][0]
    assert host["socket_timeout"] > RedisChannelLayer.brpop_timeout
    assert config.channel_layers("")["default"]["BACKEND"].endswith("InMemoryChannelLayer")
