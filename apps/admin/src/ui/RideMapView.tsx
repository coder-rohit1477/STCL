/** The ride map, drawn from the backend's own geometry.
 *
 * Two modes, exactly as the shared contract defines them:
 *
 * * `GOOGLE_STATIC` — the backend built a signed Static Maps URL, so show it.
 * * `CANVAS`        — no API key is configured. The backend sent normalised
 *                     0..1 points and this component draws them as an SVG,
 *                     badged **Preview map**. It is never labelled as Google's.
 *
 * This component adds no geometry of its own. Every point it draws came from
 * `rides.maps`, which projected the same persisted pings the student app reads.
 */

import type { RideMap } from "../api/admin";

/** SVG viewBox. The canvas plan is unitless 0..1, so any box works. */
const WIDTH = 640;
const HEIGHT = 320;
const PAD = 18;

function place(point: { x: number; y: number }): { cx: number; cy: number } {
  return {
    cx: PAD + point.x * (WIDTH - PAD * 2),
    cy: PAD + point.y * (HEIGHT - PAD * 2),
  };
}

export function RideMapView({
  map,
  caption,
}: {
  map: RideMap;
  caption?: string;
}) {
  if (map.is_google && map.static_url) {
    return (
      <figure className="ride-map">
        <img src={map.static_url} alt="Map of the ride route" loading="lazy" />
        <figcaption className="muted">
          Google Maps{caption ? ` · ${caption}` : ""}
        </figcaption>
      </figure>
    );
  }

  const { pickup, dropoff, driver, trail } = map.canvas;
  const p = place(pickup);
  const d = place(dropoff);
  const path = [pickup, ...trail, dropoff].map(place);
  const polyline = path.map((point) => `${point.cx},${point.cy}`).join(" ");

  return (
    <figure className="ride-map">
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label="Preview map of the ride route"
        className="map-canvas"
      >
        <rect x="0" y="0" width={WIDTH} height={HEIGHT} className="map-bg" rx="12" />

        {/* The route so far, then the straight line to the destination. */}
        <polyline points={polyline} className="map-route" />

        <circle cx={p.cx} cy={p.cy} r="8" className="map-pickup" />
        <text x={p.cx} y={p.cy - 14} className="map-label" textAnchor="middle">
          Pickup
        </text>

        <circle cx={d.cx} cy={d.cy} r="8" className="map-dropoff" />
        <text x={d.cx} y={d.cy - 14} className="map-label" textAnchor="middle">
          Drop-off
        </text>

        {driver && (
          <>
            <circle {...place(driver)} r="10" className="map-driver-halo" />
            <circle {...place(driver)} r="6" className="map-driver" />
            <text
              x={place(driver).cx}
              y={place(driver).cy + 24}
              className="map-label"
              textAnchor="middle"
            >
              Driver
            </text>
          </>
        )}
      </svg>
      <figcaption className="muted">
        <span className="badge">Preview map</span> Drawn from the ride&rsquo;s own
        coordinates — no Google Maps key is configured
        {caption ? ` · ${caption}` : ""}.
      </figcaption>
    </figure>
  );
}
