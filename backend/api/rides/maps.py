"""Map rendering and ETA, layered on top of the Phase 2 tracking data.

This module adds no source of truth. It reads the coordinates
`rides.tracking` already persists and produces two things a client can draw:

* a **Google Static Maps URL**, when an API key is configured. Static Maps is
  chosen over an embedded SDK deliberately: it needs no plugin, no platform
  build and no native view, so the same URL works in Flutter, the React admin
  and a browser. The URL builder is pure and unit-tested; whether Google renders
  it depends on the key, which this environment does not have.
* a **canvas plan**, the development fallback: normalised 0..1 coordinates the
  client draws itself. Clearly labelled as a preview, never described as Google
  Maps.

ETA is an estimate derived from remaining distance and a fixed assumed speed.
It is **not** traffic-aware — there is no Directions API call anywhere in this
file, and the payload names the basis so a client cannot imply otherwise.
"""

from __future__ import annotations

import urllib.parse
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings

from core import domain
from rides import tracking

#: Assumed average speed for ETA, in km/h. Jaipur city traffic, eyeballed.
#: A single constant keeps the estimate deterministic and inspectable.
ASSUMED_SPEED_KMH = Decimal("22")

#: Never promise under a minute; arrival is never that precise.
MINIMUM_ETA_MINUTES = 1

STATIC_MAPS_URL = "https://maps.googleapis.com/maps/api/staticmap"
STATIC_MAP_SIZE = "640x360"
STATIC_MAP_SCALE = "2"


def maps_configured() -> bool:
    """Whether a Google Maps key is present."""
    return bool(settings.GOOGLE_MAPS_API_KEY)


def map_mode() -> str:
    """Which renderer the client should use."""
    return domain.MAP_MODE_GOOGLE_STATIC if maps_configured() else domain.MAP_MODE_CANVAS


def eta_minutes(distance_km: Decimal | None) -> int | None:
    """Minutes to cover `distance_km` at the assumed average speed.

    Returns None when there is no distance to cover — better than showing a
    fabricated number.
    """
    if distance_km is None:
        return None
    if distance_km <= 0:
        return 0
    minutes = (Decimal(distance_km) / ASSUMED_SPEED_KMH) * 60
    rounded = int(minutes.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return max(rounded, MINIMUM_ETA_MINUTES)


def static_map_url(
    *,
    pickup: tuple[Decimal, Decimal],
    dropoff: tuple[Decimal, Decimal],
    driver: tuple[Decimal, Decimal] | None = None,
    trail: list[tuple[Decimal, Decimal]] | None = None,
) -> str | None:
    """A Google Static Maps URL showing the route, or None without a key.

    Markers: green `P` pickup, red `D` destination, blue `•` driver. The trail is
    drawn as a path so the journey so far is visible.
    """
    key = settings.GOOGLE_MAPS_API_KEY
    if not key:
        return None

    def point(coordinate: tuple[Decimal, Decimal]) -> str:
        return f"{coordinate[0]},{coordinate[1]}"

    params: list[tuple[str, str]] = [
        ("size", STATIC_MAP_SIZE),
        ("scale", STATIC_MAP_SCALE),
        ("maptype", "roadmap"),
        ("markers", f"color:green|label:P|{point(pickup)}"),
        ("markers", f"color:red|label:D|{point(dropoff)}"),
    ]

    if driver is not None:
        params.append(("markers", f"color:blue|label:C|{point(driver)}"))

    path_points = [point(pickup)]
    if trail:
        path_points.extend(point(sample) for sample in trail)
    path_points.append(point(dropoff))
    params.append(("path", "weight:4|color:0x1d4ed8ff|" + "|".join(path_points)))

    params.append(("key", key))
    return f"{STATIC_MAPS_URL}?{urllib.parse.urlencode(params)}"


def canvas_plan(
    *,
    pickup: tuple[Decimal, Decimal],
    dropoff: tuple[Decimal, Decimal],
    driver: tuple[Decimal, Decimal] | None = None,
    trail: list[tuple[Decimal, Decimal]] | None = None,
) -> dict:
    """Normalised geometry for the fallback map the client draws itself.

    Every point is projected into 0..1 within the bounding box of the route and
    the trail, with a margin, so a client can paint it at any size without
    knowing anything about geography. Latitude is flipped so 0 is the top of the
    canvas, matching screen coordinates.
    """
    points: list[tuple[Decimal, Decimal]] = [pickup, dropoff]
    if driver is not None:
        points.append(driver)
    if trail:
        points.extend(trail)

    latitudes = [float(latitude) for latitude, _ in points]
    longitudes = [float(longitude) for _, longitude in points]

    min_lat, max_lat = min(latitudes), max(latitudes)
    min_lon, max_lon = min(longitudes), max(longitudes)

    # Guard a degenerate box, and leave a margin so markers are not on the edge.
    lat_span = (max_lat - min_lat) or 0.01
    lon_span = (max_lon - min_lon) or 0.01
    margin = 0.12
    min_lat -= lat_span * margin
    max_lat += lat_span * margin
    min_lon -= lon_span * margin
    max_lon += lon_span * margin

    def project(coordinate: tuple[Decimal, Decimal]) -> dict[str, float]:
        latitude, longitude = float(coordinate[0]), float(coordinate[1])
        x = (longitude - min_lon) / (max_lon - min_lon)
        # Flip: higher latitude is further north, which is higher on screen.
        y = 1.0 - (latitude - min_lat) / (max_lat - min_lat)
        return {"x": round(x, 4), "y": round(y, 4)}

    return {
        "pickup": project(pickup),
        "dropoff": project(dropoff),
        "driver": project(driver) if driver is not None else None,
        "trail": [project(sample) for sample in (trail or [])],
    }


def build_map(ride, latest, trail) -> dict:
    """The map block added to the tracking payload.

    Always returns both a mode and the geometry for that mode, so the client
    never has to guess and never silently renders the wrong thing.
    """
    pickup = (ride.pickup_latitude, ride.pickup_longitude)
    dropoff = (ride.dropoff_latitude, ride.dropoff_longitude)
    driver = (latest.latitude, latest.longitude) if latest is not None else None
    samples = [(ping.latitude, ping.longitude) for ping in trail]

    mode = map_mode()
    return {
        "mode": mode,
        "is_google": mode == domain.MAP_MODE_GOOGLE_STATIC,
        "static_url": static_map_url(pickup=pickup, dropoff=dropoff, driver=driver, trail=samples),
        "canvas": canvas_plan(pickup=pickup, dropoff=dropoff, driver=driver, trail=samples),
        "pickup": {"latitude": str(pickup[0]), "longitude": str(pickup[1])},
        "dropoff": {"latitude": str(dropoff[0]), "longitude": str(dropoff[1])},
    }


def route_distance_km(ride) -> Decimal:
    """Straight-line pickup-to-drop-off distance, for a trip summary."""
    return tracking.distance_km(
        (ride.pickup_latitude, ride.pickup_longitude),
        (ride.dropoff_latitude, ride.dropoff_longitude),
    )
