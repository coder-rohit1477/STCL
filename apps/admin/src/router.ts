/** A hash router, in about forty lines.
 *
 * The panel has seven screens and no nested layouts, so a routing library would
 * be a dependency carrying features nothing here uses. The hash also means the
 * built panel can be served from any static path without server rewrites.
 */

import { useEffect, useState } from "react";

export const ROUTES = [
  "dashboard",
  "verification",
  "students",
  "drivers",
  "rides",
  "sos",
  "complaints",
  "payments",
] as const;

export type Route = (typeof ROUTES)[number];

export const ROUTE_TITLES: Readonly<Record<Route, string>> = {
  dashboard: "Dashboard",
  verification: "Driver verification",
  students: "Students",
  drivers: "Drivers",
  rides: "Rides",
  sos: "SOS",
  complaints: "Complaints",
  payments: "Payments",
};

const DEFAULT_ROUTE: Route = "dashboard";

/** Parse `#/rides/<id>` into a route and an optional detail id. */
export function parseHash(hash: string): { route: Route; id: string | null } {
  const [head, id] = hash.replace(/^#\/?/, "").split("/");
  const route = (ROUTES as readonly string[]).includes(head) ? (head as Route) : DEFAULT_ROUTE;
  return { route, id: id || null };
}

export function hrefFor(route: Route, id?: string): string {
  return id ? `#/${route}/${id}` : `#/${route}`;
}

/** The current route, kept in step with the address bar and the back button. */
export function useRoute(): { route: Route; id: string | null } {
  const [location, setLocation] = useState(() => parseHash(window.location.hash));

  useEffect(() => {
    const onChange = () => setLocation(parseHash(window.location.hash));
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);

  return location;
}

export function navigate(route: Route, id?: string): void {
  window.location.hash = hrefFor(route, id);
}
