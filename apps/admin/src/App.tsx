/** The STCL web application: an admin panel and a student portal, one build.
 *
 * Which shell renders is decided by the role on `/auth/me/` — the backend's
 * answer, not something this file infers. That choice is a routing decision and
 * nothing more: a student who somehow reached an admin screen would still have
 * every one of its calls refused, because authority lives in the API.
 *
 * Deliberately not here: any authorisation logic. A screen's buttons come from
 * what the backend allows, not from a role check in this file.
 */

import { useEffect, useState } from "react";
import { fetchHealth, type HealthResponse } from "./api/client";
import { SessionProvider } from "./auth/session";
import { useSession } from "./auth/sessionContext";
import { ADMIN_ROUTES, hrefFor, ROUTE_TITLES, useAdminRoute, type Route } from "./router";
import { ComplaintsScreen } from "./screens/ComplaintsScreen";
import { DashboardScreen } from "./screens/DashboardScreen";
import { DriversScreen } from "./screens/DriversScreen";
import { LoginScreen } from "./screens/LoginScreen";
import { PaymentsScreen } from "./screens/PaymentsScreen";
import { RidesScreen } from "./screens/RidesScreen";
import { SosScreen } from "./screens/SosScreen";
import { StudentsScreen } from "./screens/StudentsScreen";
import { StudentShell } from "./screens/student/StudentShell";
import { VerificationScreen } from "./screens/VerificationScreen";
import "./App.css";

export default function App() {
  return (
    <SessionProvider>
      <Panel />
    </SessionProvider>
  );
}

function Panel() {
  const { isSignedIn, user } = useSession();
  if (!isSignedIn) return <LoginScreen />;

  switch (user?.role) {
    case "ADMIN":
      return <AdminShell />;
    case "STUDENT":
      return <StudentShell />;
    default:
      return <NoWebPortalNotice />;
  }
}

/** Drivers and guardians use the mobile app; there is no web experience yet. */
function NoWebPortalNotice() {
  const { user, signOut } = useSession();
  return (
    <main className="signin">
      <div className="signin-card">
        <h1>STCL</h1>
        <p className="muted">
          There is no web portal for {user?.role?.toLowerCase() ?? "this"} accounts yet. Please use
          the STCL mobile app.
        </p>
        <button type="button" className="secondary" onClick={signOut}>
          Sign out
        </button>
      </div>
    </main>
  );
}

function AdminShell() {
  const { user, signOut } = useSession();
  const { route, id } = useAdminRoute();

  return (
    <div className="layout">
      <Sidebar active={route} />

      <main className="content">
        <div className="topbar">
          <span className="crumb">{ROUTE_TITLES[route]}</span>
          <div className="topbar-right">
            <span className="muted">
              {user?.full_name} · <span className="mono">{user?.phone}</span>
            </span>
            <button type="button" className="secondary small-button" onClick={signOut}>
              Sign out
            </button>
          </div>
        </div>

        <div className="screen">
          <AdminScreen route={route} id={id} />
        </div>

        <BackendStatus />
      </main>
    </div>
  );
}

function AdminScreen({ route, id }: { route: Route; id: string | null }) {
  switch (route) {
    case "dashboard":
      return <DashboardScreen />;
    case "verification":
      return <VerificationScreen />;
    case "students":
      return <StudentsScreen />;
    case "drivers":
      return <DriversScreen />;
    case "rides":
      return <RidesScreen rideId={id} />;
    case "sos":
      return <SosScreen />;
    case "complaints":
      return <ComplaintsScreen />;
    case "payments":
      return <PaymentsScreen />;
    default:
      return <DashboardScreen />;
  }
}

/** Payments sits below a divider: it is a read-only extra, not a core screen. */
const CORE_ROUTES = ADMIN_ROUTES.filter((route) => route !== "payments");

function Sidebar({ active }: { active: Route }) {
  return (
    <nav className="sidebar" aria-label="Admin sections">
      <div className="brand">
        <strong>STCL</strong>
        <span className="muted">Admin</span>
      </div>

      <ul>
        {CORE_ROUTES.map((route) => (
          <li key={route}>
            <a
              href={hrefFor(route)}
              className={route === active ? "nav-item nav-active" : "nav-item"}
              aria-current={route === active ? "page" : undefined}
            >
              {ROUTE_TITLES[route]}
            </a>
          </li>
        ))}
      </ul>

      <div className="nav-divider" />

      <ul>
        <li>
          <a
            href={hrefFor("payments")}
            className={active === "payments" ? "nav-item nav-active" : "nav-item"}
            aria-current={active === "payments" ? "page" : undefined}
          >
            {ROUTE_TITLES.payments}
            <span className="nav-hint">read-only</span>
          </a>
        </li>
      </ul>
    </nav>
  );
}

/** The footer that says which integrations are real. Honest by construction. */
function BackendStatus() {
  const [health, setHealth] = useState<HealthResponse | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchHealth()
      .then((result) => {
        if (!cancelled) setHealth(result);
      })
      .catch(() => {
        // The screens already report a backend they cannot reach; the footer
        // simply stays quiet rather than adding a second alarm.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (!health) return null;

  return (
    <footer className="status-bar">
      <span>
        Backend <strong className={health.status === "ok" ? "ok" : "error"}>{health.status}</strong>
      </span>
      <span>contract {health.contract_version}</span>
      {Object.entries(health.integrations).map(([name, mode]) => (
        <span key={name} className={mode === "configured" ? "ok" : "muted"}>
          {name}: {mode}
        </span>
      ))}
      {health.demo_mode && <span className="muted">demo mode</span>}
    </footer>
  );
}
