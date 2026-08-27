/** Ride monitoring: the register, and one ride in detail.
 *
 * The register covers every stage — requested, accepted, active, completed,
 * cancelled — with the student, the driver, the fare and the state in one row.
 * Clicking a ride opens its detail, which shows the map, the ETA and the
 * remaining distance built from the *same* tracking feed the student's app
 * polls. This screen never advances a ride: the driver owns the lifecycle, and
 * there is no admin endpoint that would let it.
 */

import { useCallback, useState } from "react";
import { fetchRide, fetchRides, type RideFilter } from "../api/admin";
import { hrefFor, navigate } from "../router";
import { dash, dateTime, kilometres, minutes, relative, rupees, timeOnly } from "../ui/format";
import {
  EmptyState,
  ErrorPanel,
  Facts,
  Loading,
  ScreenHead,
  StaleBanner,
  StatePill,
  Table,
  Tabs,
} from "../ui/primitives";
import { RideMapView } from "../ui/RideMapView";
import { useEndpoint } from "../ui/useEndpoint";

/** An active ride moves. The register and the detail both re-read while open. */
const POLL_MS = 10_000;

const FILTERS: ReadonlyArray<{ value: RideFilter; label: string }> = [
  { value: "ACTIVE", label: "Active" },
  { value: "REQUESTED", label: "Requested" },
  { value: "COMPLETED", label: "Completed" },
  { value: "CANCELLED", label: "Cancelled" },
  { value: "ALL", label: "All" },
];

const HEADERS = ["Ride", "Student", "Driver", "Vehicle", "Route", "Fare", "State", "When"] as const;

export function RidesScreen({ rideId }: { rideId: string | null }) {
  if (rideId) return <RideDetailScreen rideId={rideId} />;
  return <RideRegister />;
}

function RideRegister() {
  const [filter, setFilter] = useState<RideFilter>("ACTIVE");
  const [query, setQuery] = useState("");
  const [applied, setApplied] = useState("");

  const { load, lastRead, staleError, refresh } = useEndpoint(
    useCallback(() => fetchRides(filter, applied), [filter, applied]),
    POLL_MS,
  );

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    setApplied(query.trim());
  };

  return (
    <>
      <ScreenHead
        title="Rides"
        subtitle={
          lastRead
            ? `${load.status === "ready" ? load.data.length : "…"} shown · read ${lastRead.toLocaleTimeString()}`
            : undefined
        }
      >
        <form onSubmit={submit} className="search">
          <input
            aria-label="Search rides"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Student, driver or address"
          />
          <button type="submit" className="secondary">
            Search
          </button>
        </form>
      </ScreenHead>

      <Tabs options={FILTERS} active={filter} onChange={setFilter} />

      {staleError && <StaleBanner message={staleError} onRetry={() => void refresh()} />}
      {load.status === "loading" && <Loading />}
      {load.status === "error" && (
        <ErrorPanel message={load.message} onRetry={() => void refresh()} />
      )}

      {load.status === "ready" &&
        (load.data.length === 0 ? (
          <EmptyState
            title={filter === "ACTIVE" ? "Nothing on the road" : "No rides here"}
            description={
              filter === "ACTIVE"
                ? "A ride appears once a driver has accepted it. Requested rides are on their own tab — nobody is driving yet."
                : undefined
            }
          />
        ) : (
          <Table headers={HEADERS}>
            {load.data.map((ride) => (
              <tr
                key={ride.id}
                className="row-link"
                onClick={() => navigate("rides", ride.id)}
                tabIndex={0}
                onKeyDown={(event) => {
                  if (event.key === "Enter") navigate("rides", ride.id);
                }}
              >
                <td className="mono">
                  <a href={hrefFor("rides", ride.id)}>#{ride.reference}</a>
                  <div className="muted small">{ride.ride_type_label}</div>
                </td>
                <td>
                  <strong>{ride.student_name}</strong>
                  <div className="muted small">{ride.university_id}</div>
                </td>
                <td>{dash(ride.driver_name)}</td>
                <td className="mono">{dash(ride.vehicle_registration)}</td>
                <td className="route-cell">
                  {ride.pickup_address}
                  <div className="muted small">→ {ride.dropoff_address}</div>
                </td>
                <td className="numeric">{rupees(ride.fare_amount)}</td>
                <td>
                  <StatePill state={ride.state} label={ride.state_label} />
                </td>
                <td>{relative(ride.created_at)}</td>
              </tr>
            ))}
          </Table>
        ))}
    </>
  );
}

function RideDetailScreen({ rideId }: { rideId: string }) {
  const { load, lastRead, staleError, refresh } = useEndpoint(
    useCallback(() => fetchRide(rideId), [rideId]),
    POLL_MS,
  );

  if (load.status === "loading") return <Loading label="Reading the ride…" />;
  if (load.status === "error") {
    return (
      <>
        <BackLink />
        <ErrorPanel message={load.message} onRetry={() => void refresh()} />
      </>
    );
  }

  const ride = load.data;

  return (
    <>
      <BackLink />
      <ScreenHead
        title={`Ride #${ride.reference}`}
        subtitle={
          lastRead ? `${ride.ride_type_label} · read ${lastRead.toLocaleTimeString()}` : undefined
        }
      >
        <StatePill state={ride.state} label={ride.state_label} />
      </ScreenHead>

      {staleError && <StaleBanner message={staleError} onRetry={() => void refresh()} />}

      <div className="detail-grid">
        <section className="panel">
          <h3>Student</h3>
          <Facts
            rows={[
              { term: "Name", value: ride.student_name },
              { term: "University ID", value: ride.university_id },
              {
                term: "Phone",
                value: <span className="mono">{ride.student_phone}</span>,
              },
            ]}
          />
        </section>

        <section className="panel">
          <h3>Driver</h3>
          {ride.driver_name ? (
            <Facts
              rows={[
                { term: "Name", value: ride.driver_name },
                {
                  term: "Phone",
                  value: <span className="mono">{dash(ride.driver_phone)}</span>,
                },
                {
                  term: "Licence",
                  value: <span className="mono">{dash(ride.licence_number)}</span>,
                },
              ]}
            />
          ) : (
            <p className="muted">Not assigned yet — this ride is still looking for a driver.</p>
          )}
        </section>

        <section className="panel">
          <h3>Vehicle</h3>
          {ride.vehicle ? (
            <Facts
              rows={[
                {
                  term: "Registration",
                  value: <span className="mono">{ride.vehicle.registration_number}</span>,
                },
                {
                  term: "Make and model",
                  value: `${ride.vehicle.make} ${ride.vehicle.model}`,
                },
                { term: "Colour", value: dash(ride.vehicle.colour) },
                {
                  term: "RC",
                  value: <StatePill state={ride.vehicle.verification_state} />,
                },
              ]}
            />
          ) : (
            <p className="muted">No vehicle attached.</p>
          )}
        </section>

        <section className="panel">
          <h3>Trip</h3>
          <Facts
            rows={[
              { term: "Fare", value: rupees(ride.fare_amount) },
              { term: "Distance", value: kilometres(ride.distance_km) },
              {
                term: "Remaining",
                value: ride.is_trackable ? kilometres(ride.distance_remaining_km) : "—",
              },
              {
                term: "ETA",
                value: ride.is_trackable ? minutes(ride.eta_minutes) : "—",
              },
              { term: "Booked", value: dateTime(ride.created_at) },
              { term: "Pickup at", value: dateTime(ride.pickup_at) },
            ]}
          />
        </section>
      </div>

      <section>
        <h3>Route</h3>
        <p className="muted">
          {ride.pickup_address} → {ride.dropoff_address}
        </p>
        <RideMapView
          map={ride.map}
          caption={
            ride.latest_location
              ? `driver reported ${timeOnly(ride.latest_location.recorded_at)}`
              : "no driver location reported yet"
          }
        />
        {ride.eta_minutes !== null && (
          <p className="muted footnote">
            The ETA assumes a fixed average speed
            {ride.latest_location?.is_simulated
              ? " and the driver location is from the simulated feed"
              : ""}
            . It is <strong>not</strong> traffic-aware.
          </p>
        )}
        {!ride.latest_location && (
          <p className="muted footnote">
            No location has been reported for this ride, so the map shows the route
            only — no driver marker is invented.
          </p>
        )}
      </section>

      <section>
        <h3>Timeline</h3>
        <Facts
          rows={[
            { term: "Requested", value: dateTime(ride.created_at) },
            { term: "Accepted", value: dateTime(ride.accepted_at) },
            { term: "Driver arrived", value: dateTime(ride.arrived_at) },
            { term: "Trip started", value: dateTime(ride.started_at) },
            { term: "Completed", value: dateTime(ride.completed_at) },
            // Only shown when it happened: an empty "Cancelled" row on a
            // completed ride would read as a missing value, not as good news.
            ...(ride.cancelled_at
              ? [
                  { term: "Cancelled", value: dateTime(ride.cancelled_at) },
                  { term: "Cancelled by", value: dash(ride.cancelled_by_role) },
                  { term: "Reason", value: dash(ride.cancellation_reason) },
                ]
              : []),
          ]}
        />
      </section>

      <p className="muted footnote">
        Monitoring only. The lifecycle belongs to the assigned driver — there is no
        admin endpoint that advances or cancels a ride.
        {ride.allowed_transitions.length > 0 && (
          <>
            {" "}
            From <code>{ride.state}</code> this ride can next become{" "}
            {ride.allowed_transitions.map((state) => (
              <code key={state}>{state}</code>
            ))}
            .
          </>
        )}
      </p>
    </>
  );
}

function BackLink() {
  return (
    <a className="back-link" href={hrefFor("rides")}>
      ← All rides
    </a>
  );
}
