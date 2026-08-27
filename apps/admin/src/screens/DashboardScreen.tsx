/** The overview screen.
 *
 * Every figure comes from `GET /admin/dashboard/`. There is not a single
 * hardcoded number in this file, and the tiles that would be alarming if wrong —
 * open alerts, drivers awaiting review — link to the screen that acts on them.
 */

import { useCallback } from "react";
import { fetchDashboard } from "../api/admin";
import { navigate } from "../router";
import { rupeesShort } from "../ui/format";
import {
  ErrorPanel,
  Loading,
  ScreenHead,
  StaleBanner,
  StatGrid,
  StatTile,
} from "../ui/primitives";
import { useEndpoint } from "../ui/useEndpoint";

/** The dashboard re-reads on a timer: it is the screen left open on a wall. */
const POLL_MS = 15_000;

export function DashboardScreen() {
  const { load, lastRead, staleError, refresh } = useEndpoint(
    useCallback(() => fetchDashboard(), []),
    POLL_MS,
  );

  if (load.status === "loading") return <Loading label="Reading the dashboard…" />;
  if (load.status === "error") {
    return <ErrorPanel message={load.message} onRetry={() => void refresh()} />;
  }

  const { students, drivers, rides, revenue, sos, complaints } = load.data;
  const openComplaints = complaints.OPEN + complaints.IN_REVIEW;

  return (
    <>
      <ScreenHead
        title="Dashboard"
        subtitle={
          lastRead
            ? `Live figures · read ${lastRead.toLocaleTimeString()}`
            : "Live figures from the backend"
        }
      >
        <button type="button" className="secondary" onClick={() => void refresh()}>
          Refresh
        </button>
      </ScreenHead>

      {staleError && <StaleBanner message={staleError} onRetry={() => void refresh()} />}

      {sos.open > 0 && (
        <button type="button" className="banner banner-alert" onClick={() => navigate("sos")}>
          <strong>
            🚨 {sos.open} active emergency {sos.open === 1 ? "alert" : "alerts"}
          </strong>
          <span>Open the SOS queue →</span>
        </button>
      )}

      {drivers.awaiting_review > 0 && (
        <button
          type="button"
          className="banner banner-warn"
          onClick={() => navigate("verification")}
        >
          <strong>
            {drivers.awaiting_review}{" "}
            {drivers.awaiting_review === 1 ? "driver is" : "drivers are"} waiting on
            verification
          </strong>
          <span>Review documents →</span>
        </button>
      )}

      <section>
        <h3>People</h3>
        <StatGrid>
          <StatTile label="Students" value={students.total} />
          <StatTile label="Drivers" value={drivers.total} />
          <StatTile
            label="Verified"
            value={drivers.verified}
            hint="drivers cleared to work"
            tone="ok"
          />
          <StatTile
            label="Pending"
            value={drivers.pending}
            hint={`${drivers.awaiting_review} awaiting review`}
            tone={drivers.awaiting_review > 0 ? "warn" : "default"}
          />
          <StatTile label="Online now" value={drivers.online} hint="drivers taking requests" />
        </StatGrid>
      </section>

      <section>
        <h3>Rides</h3>
        <StatGrid>
          <StatTile
            label="Active rides"
            value={rides.active}
            hint="accepted, arriving or under way"
            tone={rides.active > 0 ? "ok" : "default"}
          />
          <StatTile label="Requested" value={rides.requested} hint="awaiting a driver" />
          <StatTile label="Completed" value={rides.completed} />
          <StatTile label="Cancelled" value={rides.cancelled} />
        </StatGrid>
      </section>

      <section>
        <h3>Revenue</h3>
        <StatGrid>
          <StatTile
            label="Collected"
            value={rupeesShort(revenue.collected)}
            hint={`${revenue.payments_paid} settled payments`}
            tone="ok"
          />
          <StatTile label="From rides" value={rupeesShort(revenue.from_rides)} />
          <StatTile
            label="From plans"
            value={rupeesShort(revenue.from_subscriptions)}
            hint={`${revenue.active_subscriptions} active`}
          />
          <StatTile
            label="Awaiting payment"
            value={revenue.payments_pending}
            hint="not counted as revenue"
          />
          <StatTile label="Refunded" value={rupeesShort(revenue.refunded)} />
        </StatGrid>
        {revenue.is_sandbox && (
          <p className="muted footnote">
            Every payment above is a <strong>sandbox</strong> transaction. No real
            money has moved.
          </p>
        )}
      </section>

      <section>
        <h3>Safety and complaints</h3>
        <StatGrid>
          <StatTile
            label="Active SOS"
            value={sos.open}
            hint={`${sos.triggered} unacknowledged`}
            tone={sos.open > 0 ? "alert" : "ok"}
          />
          <StatTile label="Alerts resolved" value={sos.resolved} />
          <StatTile
            label="Open complaints"
            value={openComplaints}
            hint={`${complaints.IN_REVIEW} in review`}
            tone={openComplaints > 0 ? "warn" : "ok"}
          />
          <StatTile label="Complaints resolved" value={complaints.RESOLVED} />
        </StatGrid>
      </section>
    </>
  );
}
