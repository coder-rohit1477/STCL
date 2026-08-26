/** The generated contract must stay in sync with the backend's state machine. */

import { describe, expect, it } from "vitest";
import {
  canTransition,
  rideStates,
  rideTransitions,
  roles,
  terminalRideStates,
  type RideState,
} from "./generated";

describe("shared domain contract", () => {
  it("exposes all four STCL roles", () => {
    expect(roles.map((r) => r.value)).toEqual([
      "STUDENT",
      "DRIVER",
      "ADMIN",
      "GUARDIAN",
    ]);
  });

  it("exposes the six SRS ride states in order", () => {
    expect(rideStates.map((s) => s.value)).toEqual([
      "REQUESTED",
      "ACCEPTED",
      "DRIVER_ARRIVING",
      "IN_PROGRESS",
      "COMPLETED",
      "CANCELLED",
    ]);
  });

  it("allows the happy path", () => {
    expect(canTransition("REQUESTED", "ACCEPTED")).toBe(true);
    expect(canTransition("ACCEPTED", "DRIVER_ARRIVING")).toBe(true);
    expect(canTransition("DRIVER_ARRIVING", "IN_PROGRESS")).toBe(true);
    expect(canTransition("IN_PROGRESS", "COMPLETED")).toBe(true);
  });

  it("rejects skipped and reversed transitions", () => {
    expect(canTransition("REQUESTED", "IN_PROGRESS")).toBe(false);
    expect(canTransition("COMPLETED", "REQUESTED")).toBe(false);
    expect(canTransition("CANCELLED", "ACCEPTED")).toBe(false);
  });

  it("treats COMPLETED and CANCELLED as terminal", () => {
    expect(terminalRideStates).toEqual(["COMPLETED", "CANCELLED"]);
    for (const state of terminalRideStates) {
      expect(rideTransitions[state]).toEqual([]);
    }
  });

  it("never points at an unknown state", () => {
    const known = new Set<RideState>(rideStates.map((s) => s.value));
    for (const targets of Object.values(rideTransitions)) {
      for (const target of targets) expect(known.has(target)).toBe(true);
    }
  });
});
