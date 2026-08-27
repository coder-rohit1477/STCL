/** The admin emergency queue.
 *
 * Every alert still needing attention, with the student, their ride state and
 * where they were when they pressed the button. Acknowledging and resolving both
 * go through the backend — this panel never changes an alert locally.
 *
 * Requires an admin token. Sign-in lives in a later phase, so the token is
 * pasted in for now and the panel says so rather than pretending otherwise.
 */

import { useCallback, useEffect, useState } from "react";
import {
  acknowledgeAlert,
  fetchOpenAlerts,
  resolveAlert,
  type SosEvent,
} from "./api/sos";
import { ApiError, getAccessToken, setAccessToken } from "./api/client";

/** How often the queue re-reads the backend. Emergencies should not go stale. */
const POLL_MS = 10_000;

type Load =
  | { status: "loading" }
  | { status: "ready"; alerts: SosEvent[] }
  | { status: "error"; message: string };

export function SosQueue() {
  const [load, setLoad] = useState<Load>({ status: "loading" });
  const [token, setToken] = useState(() => getAccessToken() ?? "");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [lastPolled, setLastPolled] = useState<Date | null>(null);

  const refresh = useCallback(async () => {
    // The token-entry state is derived during render, so there is nothing to
    // set here when there is no token yet.
    if (!getAccessToken()) return;
    try {
      const alerts = await fetchOpenAlerts();
      setLoad({ status: "ready", alerts });
      setLastPolled(new Date());
    } catch (error: unknown) {
      const message =
        error instanceof ApiError
          ? error.status === 403
            ? "That token is not an admin account."
            : error.status === 401
              ? "That token has expired. Paste a fresh one."
              : `The server returned ${error.status}.`
          : "Could not reach the backend. Is the Django server running?";
      setLoad({ status: "error", message });
    }
  }, []);

  useEffect(() => {
    void refresh();
    const timer = setInterval(() => void refresh(), POLL_MS);
    return () => clearInterval(timer);
  }, [refresh]);

  const act = async (
    id: string,
    action: (id: string) => Promise<SosEvent>,
  ) => {
    setBusyId(id);
    try {
      await action(id);
      await refresh();
    } catch (error: unknown) {
      const message =
        error instanceof ApiError
          ? error.status === 400
            ? "That alert has already moved on. Refreshing."
            : `The server returned ${error.status}.`
          : "Could not reach the backend.";
      setLoad({ status: "error", message });
    } finally {
      setBusyId(null);
    }
  };

  const signIn = (event: React.FormEvent) => {
    event.preventDefault();
    setAccessToken(token.trim() || null);
    void refresh();
  };

  if (!getAccessToken()) {
    return (
      <section>
        <h2>Emergency queue</h2>
        <p className="muted">
          Paste an admin access token to load the queue. Proper admin sign-in is
          a later phase.
        </p>
        <form onSubmit={signIn} className="token-form">
          <input
            aria-label="Admin access token"
            value={token}
            onChange={(event) => setToken(event.target.value)}
            placeholder="eyJhbGciOi…"
            spellCheck={false}
          />
          <button type="submit">Load queue</button>
        </form>
      </section>
    );
  }

  return (
    <section>
      <div className="section-head">
        <h2>Emergency queue</h2>
        {load.status === "ready" && (
          <span className="muted">
            {load.alerts.length === 0
              ? "All clear"
              : `${load.alerts.length} open`}
            {lastPolled && ` · checked ${lastPolled.toLocaleTimeString()}`}
          </span>
        )}
      </div>

      {load.status === "error" && <p className="error">{load.message}</p>}
      {load.status === "loading" && <p>Loading…</p>}

      {load.status === "ready" && load.alerts.length === 0 && (
        <p className="muted">
          No open alerts. Resolved alerts leave this queue.
        </p>
      )}

      {load.status === "ready" &&
        load.alerts.map((alert) => (
          <article key={alert.id} className="alert-card">
            <header>
              <span className={`pill pill-${alert.state.toLowerCase()}`}>
                {alert.state_label}
              </span>
              <span className="muted">
                {new Date(alert.triggered_at).toLocaleString()}
              </span>
            </header>

            <h3>{alert.student_name ?? alert.raised_by_name}</h3>
            <dl>
              {alert.university_id && (
                <>
                  <dt>Student ID</dt>
                  <dd>{alert.university_id}</dd>
                </>
              )}
              <dt>Phone</dt>
              <dd>{alert.raised_by_phone}</dd>
              <dt>Location</dt>
              <dd>
                {alert.latitude}, {alert.longitude}
              </dd>
              <dt>Ride</dt>
              <dd>
                {alert.ride_state
                  ? `${alert.ride_state} → ${alert.dropoff_address}`
                  : "Not on a ride"}
              </dd>
              <dt>Recipients alerted</dt>
              <dd>{alert.alert_count}</dd>
              {alert.acknowledged_by_name && (
                <>
                  <dt>Acknowledged by</dt>
                  <dd>{alert.acknowledged_by_name}</dd>
                </>
              )}
              {alert.note && (
                <>
                  <dt>Note</dt>
                  <dd>{alert.note}</dd>
                </>
              )}
            </dl>

            <footer>
              {alert.state === "TRIGGERED" && (
                <button
                  onClick={() => void act(alert.id, acknowledgeAlert)}
                  disabled={busyId === alert.id}
                >
                  {busyId === alert.id ? "Working…" : "Acknowledge"}
                </button>
              )}
              <button
                className="secondary"
                onClick={() => void act(alert.id, (id) => resolveAlert(id))}
                disabled={busyId === alert.id}
              >
                Resolve
              </button>
            </footer>
          </article>
        ))}

      <p className="muted footnote">
        Alerts are recorded and fanned out in the database. No SMS, call or push
        is actually placed in this prototype phase.
      </p>
    </section>
  );
}
