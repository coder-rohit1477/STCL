/** The driver register — everyone, at every verification state.
 *
 * Distinct from Driver verification, which is only the queue waiting on a
 * decision. This screen answers "who is on the platform and what state are they
 * in", including the drivers who registered and never submitted anything.
 */

import { useCallback, useState } from "react";
import { fetchDrivers } from "../api/admin";
import type { VerificationState } from "../domain/generated";
import { dash, dateTime } from "../ui/format";
import {
  EmptyState,
  ErrorPanel,
  Loading,
  ScreenHead,
  StatePill,
  Table,
  Tabs,
} from "../ui/primitives";
import { useEndpoint } from "../ui/useEndpoint";

type Filter = VerificationState | "ALL";

const FILTERS: ReadonlyArray<{ value: Filter; label: string }> = [
  { value: "ALL", label: "All" },
  { value: "PENDING", label: "Pending" },
  { value: "VERIFIED", label: "Verified" },
  { value: "REJECTED", label: "Rejected" },
];

const HEADERS = [
  "Driver",
  "Licence",
  "Phone",
  "Verification",
  "Availability",
  "Vehicle",
  "Documents",
  "Verified by",
] as const;

export function DriversScreen() {
  const [filter, setFilter] = useState<Filter>("ALL");

  const { load, refresh } = useEndpoint(
    useCallback(() => fetchDrivers(filter === "ALL" ? undefined : filter), [filter]),
  );

  return (
    <>
      <ScreenHead
        title="Drivers"
        subtitle={
          load.status === "ready"
            ? `${load.data.length} ${load.data.length === 1 ? "driver" : "drivers"}`
            : undefined
        }
      >
        <button type="button" className="secondary" onClick={() => void refresh()}>
          Refresh
        </button>
      </ScreenHead>

      <Tabs options={FILTERS} active={filter} onChange={setFilter} />

      {load.status === "loading" && <Loading />}
      {load.status === "error" && (
        <ErrorPanel message={load.message} onRetry={() => void refresh()} />
      )}

      {load.status === "ready" &&
        (load.data.length === 0 ? (
          <EmptyState title="No driver in that state" />
        ) : (
          <Table headers={HEADERS}>
            {load.data.map((driver) => (
              <tr key={driver.id}>
                <td>
                  <strong>{driver.full_name}</strong>
                </td>
                <td className="mono">{driver.licence_number}</td>
                <td className="mono">{driver.phone}</td>
                <td>
                  <StatePill
                    state={driver.verification_state}
                    label={driver.verification_state_label}
                  />
                  {driver.rejection_reason && (
                    <div className="muted small">{driver.rejection_reason}</div>
                  )}
                </td>
                <td>
                  {driver.is_online ? (
                    <span className="pill pill-online">Online</span>
                  ) : (
                    <span className="muted">Offline</span>
                  )}
                  {!driver.is_verified && (
                    <div className="muted small">Cannot go online</div>
                  )}
                </td>
                <td>
                  {driver.vehicle ? (
                    <>
                      <span className="mono">{driver.vehicle.registration_number}</span>
                      <div className="muted small">
                        {driver.vehicle.make} {driver.vehicle.model}
                      </div>
                    </>
                  ) : (
                    <span className="muted">None</span>
                  )}
                </td>
                <td>
                  {driver.has_submitted_documents ? (
                    dateTime(driver.documents_submitted_at)
                  ) : (
                    <span className="muted">Not submitted</span>
                  )}
                </td>
                <td>
                  {dash(driver.verified_by_name)}
                  {driver.verified_at && (
                    <div className="muted small">{dateTime(driver.verified_at)}</div>
                  )}
                </td>
              </tr>
            ))}
          </Table>
        ))}

      <p className="muted footnote">
        Approving and rejecting happen on the Driver verification screen, which
        shows the documents alongside the decision.
      </p>
    </>
  );
}
