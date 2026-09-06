/** The hash router. Small enough to hand-roll, so worth testing properly. */

import { describe, expect, it } from "vitest";
import {
  ADMIN_ROUTES,
  hrefFor,
  parseHash,
  ROUTE_TITLES,
  ROUTES,
  STUDENT_ROUTES,
} from "./router";

describe("parseHash", () => {
  it("reads a plain route", () => {
    expect(parseHash("#/complaints")).toEqual({ route: "complaints", id: null });
  });

  it("reads a route with a detail id", () => {
    expect(parseHash("#/rides/abc-123")).toEqual({ route: "rides", id: "abc-123" });
  });

  it("tolerates a missing leading slash", () => {
    expect(parseHash("#sos")).toEqual({ route: "sos", id: null });
  });

  it("falls back to the dashboard for an empty hash", () => {
    expect(parseHash("")).toEqual({ route: "dashboard", id: null });
    expect(parseHash("#")).toEqual({ route: "dashboard", id: null });
    expect(parseHash("#/")).toEqual({ route: "dashboard", id: null });
  });

  it("falls back to the dashboard for an unknown route rather than rendering nothing", () => {
    expect(parseHash("#/not-a-screen")).toEqual({ route: "dashboard", id: null });
  });

  it("ignores anything past the detail id", () => {
    expect(parseHash("#/rides/abc/extra/parts")).toEqual({ route: "rides", id: "abc" });
  });
});

describe("hrefFor", () => {
  it("builds a route href", () => {
    expect(hrefFor("students")).toBe("#/students");
  });

  it("builds a detail href", () => {
    expect(hrefFor("rides", "abc-123")).toBe("#/rides/abc-123");
  });

  it("round-trips with parseHash for every route", () => {
    for (const route of ROUTES) {
      expect(parseHash(hrefFor(route))).toEqual({ route, id: null });
    }
  });
});

describe("the panel's screens", () => {
  it("covers exactly the seven sections plus read-only payments", () => {
    expect([...ADMIN_ROUTES]).toEqual([
      "dashboard",
      "verification",
      "students",
      "drivers",
      "rides",
      "sos",
      "complaints",
      "payments",
    ]);
  });

  it("gives the student their own four sections", () => {
    expect([...STUDENT_ROUTES]).toEqual(["home", "commute", "fees", "profile"]);
  });

  it("keeps the two role route sets disjoint", () => {
    const shared = ADMIN_ROUTES.filter((route) =>
      (STUDENT_ROUTES as readonly string[]).includes(route),
    );
    expect(shared).toEqual([]);
  });

  it("exposes every route across both roles", () => {
    expect([...ROUTES]).toEqual([...ADMIN_ROUTES, ...STUDENT_ROUTES]);
  });

  it("gives every route a title, so the top bar can never be blank", () => {
    for (const route of ROUTES) {
      expect(ROUTE_TITLES[route]).toBeTruthy();
    }
  });
});
