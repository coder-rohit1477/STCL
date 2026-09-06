/** A hash router, in about a hundred lines.
 *
 * Two role experiences and no nested layouts, so a routing library would be a
 * dependency carrying features nothing here uses. The hash also means the built
 * app can be served from any static path without server rewrites.
 *
 * Routes are grouped by role rather than pooled. That is not a security
 * boundary — every screen's authority comes from the backend refusing or
 * allowing its calls — but it does mean a student who lands on `#/drivers`
 * falls back to their own dashboard instead of rendering an admin screen that
 * would then fail every request it made.
 */

import { useEffect, useState } from "react";

export const ADMIN_ROUTES = [
  "dashboard",
  "verification",
  "students",
  "drivers",
  "rides",
  "sos",
  "complaints",
  "payments",
] as const;

export const STUDENT_ROUTES = ["home", "commute", "fees", "profile"] as const;

export type AdminRoute = (typeof ADMIN_ROUTES)[number];
export type StudentRoute = (typeof STUDENT_ROUTES)[number];
export type Route = AdminRoute | StudentRoute;

/** Every route in the application. Kept for callers that are role-agnostic. */
export const ROUTES = [...ADMIN_ROUTES, ...STUDENT_ROUTES] as const;

export const ROUTE_TITLES: Readonly<Record<Route, string>> = {
  dashboard: "Dashboard",
  verification: "Driver verification",
  students: "Students",
  drivers: "Drivers",
  rides: "Rides",
  sos: "SOS",
  complaints: "Complaints",
  payments: "Payments",
  home: "Dashboard",
  commute: "My commute",
  fees: "Monthly fees",
  profile: "My profile",
};

const DEFAULT_ADMIN_ROUTE: AdminRoute = "dashboard";
const DEFAULT_STUDENT_ROUTE: StudentRoute = "home";

/** Parse `#/rides/<id>` into a route and an optional detail id.
 *
 * `allowed` scopes the parse to one role's routes, so an admin route in a
 * student session resolves to the student default rather than to a screen that
 * role cannot use.
 */
export function parseHash(
  hash: string,
  allowed: readonly Route[] = ROUTES,
  fallback?: Route,
): { route: Route; id: string | null } {
  const [head, id] = hash.replace(/^#\/?/, "").split("/");
  const target = fallback ?? allowed[0] ?? DEFAULT_ADMIN_ROUTE;
  const route = (allowed as readonly string[]).includes(head) ? (head as Route) : target;
  return { route, id: id || null };
}

export function hrefFor(route: Route, id?: string): string {
  return id ? `#/${route}/${id}` : `#/${route}`;
}

/** The current route, kept in step with the address bar and the back button. */
export function useRoute(
  allowed: readonly Route[] = ROUTES,
  fallback?: Route,
): { route: Route; id: string | null } {
  const [location, setLocation] = useState(() =>
    parseHash(window.location.hash, allowed, fallback),
  );

  useEffect(() => {
    const onChange = () => setLocation(parseHash(window.location.hash, allowed, fallback));
    onChange();
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, [allowed, fallback]);

  return location;
}

/** The admin's routes, falling back to the admin dashboard. */
export const useAdminRoute = () => useRoute(ADMIN_ROUTES, DEFAULT_ADMIN_ROUTE);

/** The student's routes, falling back to the student dashboard. */
export const useStudentRoute = () => useRoute(STUDENT_ROUTES, DEFAULT_STUDENT_ROUTE);

export function navigate(route: Route, id?: string): void {
  window.location.hash = hrefFor(route, id);
}
