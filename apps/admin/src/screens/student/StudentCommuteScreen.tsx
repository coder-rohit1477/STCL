/** The student's cab, driver and place in the morning run.
 *
 * Occupancy is shown exactly as the backend reports it. The screen does not
 * work out how many seats are free: how full a cab is, is an assignment
 * decision, and it belongs to the service that made the assignment.
 */

import { useCallback } from "react";
import { fetchStudentCommute } from "../../api/student";
import {
  EmptyState,
  ErrorPanel,
  Facts,
  Loading,
  ScreenHead,
  StaleBanner,
  StatGrid,
  StatTile,
} from "../../ui/primitives";
import { useEndpoint } from "../../ui/useEndpoint";
import { kilometres, occupancy } from "../../ui/studentView";

export function StudentCommuteScreen() {
  const { load, staleError, refresh } = useEndpoint(useCallback(() => fetchStudentCommute(), []));

  if (load.status === "loading") return <Loading />;
  if (load.status === "error") return <ErrorPanel message={load.message} onRetry={refresh} />;

  const assignment = load.data.assignment;

  return (
    <>
      <ScreenHead title="My commute" subtitle="Your cab, your driver and where you are collected." />
      {staleError && <StaleBanner message={staleError} onRetry={refresh} />}

      {assignment === null ? (
        <EmptyState
          title="No cab assigned yet"
          description="You will see your cab, driver and pickup position here once the transport office assigns you to a route."
        />
      ) : (
        <>
          <StatGrid>
            <StatTile label="Cab" value={assignment.cab.label} hint={assignment.vehicle.registration_number} />
            <StatTile label="Seats taken" value={occupancy(assignment.cab)} hint="students on this cab" />
            <StatTile label="Your stop" value={`#${assignment.pickup_sequence}`} hint="in the pickup order" />
            <StatTile label="Pickup area" value={assignment.cluster.name} hint={`${kilometres(assignment.cluster.diameter_km)} across`} />
          </StatGrid>

          <div className="panel">
            <h3>Your driver</h3>
            <Facts
              rows={[
                { term: "Name", value: assignment.driver.full_name },
                {
                  term: "Phone",
                  value: (
                    <a className="mono" href={`tel:${assignment.driver.phone}`}>
                      {assignment.driver.phone}
                    </a>
                  ),
                },
                {
                  term: "Rating",
                  value: assignment.driver.average_rating
                    ? `${assignment.driver.average_rating} / 5`
                    : "Not rated yet",
                },
              ]}
            />
          </div>

          <div className="panel">
            <h3>Your vehicle</h3>
            <Facts
              rows={[
                {
                  term: "Registration",
                  value: <span className="mono">{assignment.vehicle.registration_number}</span>,
                },
                { term: "Vehicle", value: `${assignment.vehicle.make} ${assignment.vehicle.model}` },
                { term: "Colour", value: assignment.vehicle.colour || "—" },
              ]}
            />
          </div>

          <div className="panel">
            <h3>Your pickup</h3>
            <Facts
              rows={[
                { term: "Position in the run", value: `Stop ${assignment.pickup_sequence}` },
                { term: "From the area centre", value: kilometres(assignment.distance_from_centre_km) },
                { term: "From the previous stop", value: kilometres(assignment.leg_distance_km) },
              ]}
            />
          </div>
        </>
      )}
    </>
  );
}
