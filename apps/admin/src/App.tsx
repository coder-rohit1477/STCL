/** STCL admin panel shell.
 *
 * Phase 0 scope: prove the admin app talks to the Django backend and shares the
 * same domain contract. Driver verification, ride monitoring and complaint
 * handling screens arrive in later phases.
 */

import { useEffect, useState } from "react";
import { ApiError, fetchHealth, type HealthResponse } from "./api/client";
import { rideStates, rideTransitions, roles } from "./domain/generated";
import { SosQueue } from "./SosQueue";
import "./App.css";

type LoadState =
  | { status: "loading" }
  | { status: "ready"; health: HealthResponse }
  | { status: "error"; message: string };

export default function App() {
  const [state, setState] = useState<LoadState>({ status: "loading" });

  useEffect(() => {
    let cancelled = false;
    fetchHealth()
      .then((health) => {
        if (!cancelled) setState({ status: "ready", health });
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        const message =
          error instanceof ApiError
            ? `Backend returned ${error.status}. Is the Django server running?`
            : "Could not reach the backend. Start it with: make backend";
        setState({ status: "error", message });
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <main className="shell">
      <header>
        <h1>STCL Admin</h1>
        <p className="subtitle">Student Commute and Logistics — control panel</p>
      </header>

      <section>
        <h2>Backend status</h2>
        {state.status === "loading" && <p>Checking backend…</p>}
        {state.status === "error" && <p className="error">{state.message}</p>}
        {state.status === "ready" && (
          <dl className="status-grid">
            <dt>Service</dt>
            <dd>{state.health.status}</dd>
            <dt>Database</dt>
            <dd>{state.health.database}</dd>
            <dt>Contract version</dt>
            <dd>{state.health.contract_version}</dd>
            <dt>Demo mode</dt>
            <dd>{state.health.demo_mode ? "on" : "off"}</dd>
            {Object.entries(state.health.integrations).map(([name, mode]) => (
              <IntegrationRow key={name} name={name} mode={mode} />
            ))}
          </dl>
        )}
      </section>

      <SosQueue />

      <section>
        <h2>Roles ({roles.length})</h2>
        <ul className="chips">
          {roles.map((role) => (
            <li key={role.value}>{role.label}</li>
          ))}
        </ul>
      </section>

      <section>
        <h2>Ride state machine</h2>
        <ul className="transitions">
          {rideStates.map((rideState) => {
            const next = rideTransitions[rideState.value];
            return (
              <li key={rideState.value}>
                <code>{rideState.value}</code>
                {" → "}
                {next.length > 0 ? next.join(", ") : <em>terminal</em>}
              </li>
            );
          })}
        </ul>
      </section>

      <footer>
        <p>
          Emergency monitoring is live. Driver verification, ride monitoring and
          complaint handling are not built yet.
        </p>
      </footer>
    </main>
  );
}

function IntegrationRow({ name, mode }: { name: string; mode: string }) {
  return (
    <>
      <dt>{name}</dt>
      <dd className={mode === "configured" ? "ok" : "muted"}>{mode}</dd>
    </>
  );
}
