/** The student's overview: what they owe this month, and which cab collects them.
 *
 * Every figure is a field the API sent. Nothing is summed, discounted or
 * derived here — the dashboard is the thinnest screen in the portal on purpose.
 */

import { useCallback } from "react";
import { fetchCurrentFee, fetchStudentCommute } from "../../api/student";
import { hrefFor } from "../../router";
import {
  EmptyState,
  ErrorPanel,
  Facts,
  Loading,
  ScreenHead,
  StatGrid,
  StatTile,
} from "../../ui/primitives";
import { useEndpoint } from "../../ui/useEndpoint";
import { formatAmount, kilometres, monthName, occupancy } from "../../ui/studentView";

export function StudentDashboardScreen({ name }: { name: string }) {
  const fee = useEndpoint(useCallback(() => fetchCurrentFee(), []));
  const commute = useEndpoint(useCallback(() => fetchStudentCommute(), []));

  if (fee.load.status === "loading" || commute.load.status === "loading") return <Loading />;

  const feeError = fee.load.status === "error" ? fee.load.message : null;
  const commuteError = commute.load.status === "error" ? commute.load.message : null;
  if (feeError && commuteError) {
    return <ErrorPanel message={feeError} onRetry={() => void Promise.all([fee.refresh(), commute.refresh()])} />;
  }

  const current = fee.load.status === "ready" ? fee.load.data : null;
  const assignment = commute.load.status === "ready" ? commute.load.data.assignment : null;
  const statement = current?.statement ?? null;

  return (
    <>
      <ScreenHead
        title={`Hello, ${name.split(" ")[0]}`}
        subtitle="Your commute and this month's fee at a glance."
      />

      <StatGrid>
        <StatTile
          label={current ? monthName(current.period.year, current.period.month) : "This month"}
          value={statement ? formatAmount(statement.payable_amount) : "—"}
          hint={statement ? (statement.is_paid ? "paid" : "outstanding") : "not billed yet"}
          tone={statement && !statement.is_paid ? "warn" : "default"}
        />
        <StatTile
          label="Your cab"
          value={assignment ? assignment.cab.label : "—"}
          hint={assignment ? assignment.vehicle.registration_number : "not assigned"}
        />
        <StatTile
          label="Seats taken"
          value={assignment ? occupancy(assignment.cab) : "—"}
          hint={assignment ? "students on this cab" : "—"}
        />
        <StatTile
          label="Your stop"
          value={assignment ? `#${assignment.pickup_sequence}` : "—"}
          hint={assignment ? assignment.cluster.name : "—"}
        />
      </StatGrid>

      {feeError && <ErrorPanel message={feeError} onRetry={fee.refresh} />}
      {commuteError && <ErrorPanel message={commuteError} onRetry={commute.refresh} />}

      {assignment ? (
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
              { term: "Pickup area", value: assignment.cluster.name },
              { term: "From the area centre", value: kilometres(assignment.distance_from_centre_km) },
            ]}
          />
          <p className="muted small">
            <a href={hrefFor("commute")}>See your full commute details →</a>
          </p>
        </div>
      ) : (
        !commuteError && (
          <EmptyState
            title="No cab assigned yet"
            description="Your cab, driver and pickup position will appear here once the transport office assigns you to a route."
          />
        )
      )}

      {statement === null && !feeError && (
        <EmptyState
          title={`No statement for ${current ? monthName(current.period.year, current.period.month) : "this month"}`}
          description="Your monthly commute fee has not been prepared yet. Earlier statements are on the fees page."
        />
      )}
    </>
  );
}
