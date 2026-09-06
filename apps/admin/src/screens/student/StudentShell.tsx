/** The student portal shell: navigation, and the screen for the current route.
 *
 * `.student-shell` is what gives the portal its own red-and-beige identity. The
 * theme tokens are redefined on that class rather than on `:root`, so the admin
 * panel keeps the palette it has always had and not one admin pixel moves.
 *
 * As in the admin shell, there is no authorisation logic here. A student sees
 * these four screens because that is their experience, not because hiding a
 * link protects anything — every call these screens make is scoped to the
 * caller by the backend.
 */

import { useSession } from "../../auth/sessionContext";
import { hrefFor, ROUTE_TITLES, STUDENT_ROUTES, useStudentRoute, type Route } from "../../router";
import { StudentCommuteScreen } from "./StudentCommuteScreen";
import { StudentDashboardScreen } from "./StudentDashboardScreen";
import { StudentFeesScreen } from "./StudentFeesScreen";
import { StudentProfileScreen } from "./StudentProfileScreen";

export function StudentShell() {
  const { user, signOut } = useSession();
  const { route } = useStudentRoute();

  return (
    <div className="layout student-shell">
      <nav className="sidebar" aria-label="Student sections">
        <div className="brand">
          <strong>STCL</strong>
          <span className="muted">Student</span>
        </div>

        <ul>
          {STUDENT_ROUTES.map((item) => (
            <li key={item}>
              <a
                href={hrefFor(item)}
                className={item === route ? "nav-item nav-active" : "nav-item"}
                aria-current={item === route ? "page" : undefined}
              >
                {ROUTE_TITLES[item]}
              </a>
            </li>
          ))}
        </ul>
      </nav>

      <main className="content">
        <div className="topbar">
          <span className="crumb">{ROUTE_TITLES[route]}</span>
          <div className="topbar-right">
            <span className="muted">{user?.full_name}</span>
            <button type="button" className="secondary small-button" onClick={signOut}>
              Sign out
            </button>
          </div>
        </div>

        <div className="screen">
          <StudentScreen route={route} name={user?.full_name ?? "there"} />
        </div>
      </main>
    </div>
  );
}

function StudentScreen({ route, name }: { route: Route; name: string }) {
  switch (route) {
    case "commute":
      return <StudentCommuteScreen />;
    case "fees":
      return <StudentFeesScreen />;
    case "profile":
      return <StudentProfileScreen />;
    default:
      return <StudentDashboardScreen name={name} />;
  }
}
