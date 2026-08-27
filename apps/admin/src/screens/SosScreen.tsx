/** The emergency queue.
 *
 * Carried over from Phase 3 with one change that matters: the token-paste box is
 * gone. The queue now loads from the signed-in admin's session, and the two
 * actions still go through the backend — this panel never changes an alert
 * locally.
 *
 * The alert's state machine is its own. Acknowledging or resolving one never
 * moves a ride, which is why nothing here touches the ride endpoints.
 */

import { useCallback, useState } from "react";
import {
  acknowledgeAlert,
  fetchAllAlerts,
  fetchOpenAlerts,
  resolveAlert,
  type SosEvent,
} from "../api/sos";
import { dash, dateTime, relative } from "../ui/format";
import {
  EmptyState,
  ErrorPanel,
  Facts,
  Loading,
  ScreenHead,
  StaleBanner,
  StatePill,
  Tabs,
} from "../ui/primitives";
import { describeError, useEndpoint } from "../ui/useEndpoint";

/** How often the queue re-reads. Emergencies should not go stale. */
const POLL_MS = 10_000;

type View = "OPEN" | "ALL";

const VIEWS: ReadonlyArray<{ value: View; label: string }> = [
  { value: "OPEN", label: "Needs attention" },
  { value: "ALL", label: "All alerts" },
];

export function SosScreen() {
  const [view, setView] = useState<View>("OPEN");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const { load, lastRead, staleError, refresh } = useEndpoint(
    useCallback(() => (view === "OPEN" ? fetchOpenAlerts() : fetchAllAlerts()), [view]),
    POLL_MS,
  );

  const act = async (id: string, action: (id: string) => Promise<SosEvent>) => {
    setBusyId(id);
    setActionError(null);
    try {
      await action(id);
      await refresh();
    } catch (caught: unknown) {
      setActionError(describeError(caught));
    } finally {
      setBusyId(null);
    }
  };

  return (
    <>
      <ScreenHead
        title="Emergency alerts"
        subtitle={
          load.status === "ready"
            ? `${load.data.length === 0 ? "All clear" : `${load.data.length} shown`}${
                lastRead ? ` · checked ${lastRead.toLocaleTimeString()}` : ""
              }`
            : undefined
        }
      >
        <button type="button" className="secondary" onClick={() => void refresh()}>
          Refresh
        </button>
      </ScreenHead>

      <Tabs options={VIEWS} active={view} onChange={setView} />

      {actionError && <ErrorPanel message={actionError} />}
      {staleError && <StaleBanner message={staleError} onRetry={() => void refresh()} />}
      {load.status === "loading" && <Loading />}
      {load.status === "error" && (
        <ErrorPanel message={load.message} onRetry={() => void refresh()} />
      )}

      {load.status === "ready" &&
        (load.data.length === 0 ? (
          <EmptyState
            title={view === "OPEN" ? "No open alerts" : "No alerts have been raised"}
            description={
              view === "OPEN" ? "Resolved alerts move to the All alerts tab." : undefined
            }
          />
        ) : (
          load.data.map((alert) => (
            <AlertCard
              key={alert.id}
              alert={alert}
              busy={busyId === alert.id}
              onAcknowledge={() => void act(alert.id, acknowledgeAlert)}
              onResolve={() => void act(alert.id, (id) => resolveAlert(id))}
            />
          ))
        ))}

      <p className="muted footnote">
        Alerts are recorded and fanned out to emergency contacts, guardians and
        admins in the database. No SMS, call or push is actually placed in this
        prototype phase — every delivery row says so.
      </p>
    </>
  );
}

function AlertCard({
  alert,
  busy,
  onAcknowledge,
  onResolve,
}: {
  alert: SosEvent;
  busy: boolean;
  onAcknowledge: () => void;
  onResolve: () => void;
}) {
  return (
    <article className={alert.is_open ? "alert-card alert-open" : "alert-card"}>
      <header>
        <StatePill state={alert.state} label={alert.state_label} />
        <span className="muted">
          {dateTime(alert.triggered_at)} · {relative(alert.triggered_at)}
        </span>
      </header>

      <h3>{alert.student_name ?? alert.raised_by_name}</h3>

      <Facts
        rows={[
          // Rows appear only when there is something to say: an empty
          // "Acknowledged by" on a fresh alert would read as missing data.
          ...(alert.university_id
            ? [{ term: "Student ID", value: alert.university_id }]
            : []),
          { term: "Phone", value: <span className="mono">{alert.raised_by_phone}</span> },
          {
            term: "Location",
            value: (
              <span className="mono">
                {alert.latitude}, {alert.longitude}
              </span>
            ),
          },
          {
            term: "Ride",
            value: alert.ride_state ? (
              <>
                <StatePill state={alert.ride_state} /> to {alert.dropoff_address}
              </>
            ) : (
              "Not on a ride"
            ),
          },
          { term: "Recipients alerted", value: String(alert.alert_count) },
          ...(alert.acknowledged_by_name
            ? [{ term: "Acknowledged by", value: alert.acknowledged_by_name }]
            : []),
          ...(alert.resolved_at
            ? [{ term: "Resolved", value: dateTime(alert.resolved_at) }]
            : []),
          ...(alert.note ? [{ term: "Note", value: dash(alert.note) }] : []),
        ]}
      />

      {alert.is_open && (
        <footer className="row">
          {alert.state === "TRIGGERED" && (
            <button type="button" onClick={onAcknowledge} disabled={busy}>
              {busy ? "Working…" : "Acknowledge"}
            </button>
          )}
          <button type="button" className="secondary" onClick={onResolve} disabled={busy}>
            Resolve
          </button>
        </footer>
      )}
    </article>
  );
}
