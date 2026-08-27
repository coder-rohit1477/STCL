/** Complaint handling: Open, In review, Resolved.
 *
 * Each complaint shows who raised it, the ride it is about, what they said and
 * the admin's response. Moving a complaint on goes through the backend, which
 * enforces the lifecycle — including that closing one requires a response the
 * student will actually see.
 *
 * Resolving a complaint never moves the ride it is about. That is a backend
 * invariant, and this screen has no ride endpoint to break it with.
 */

import { useCallback, useState } from "react";
import {
  fetchComplaints,
  setComplaintState,
  type Complaint,
  type ComplaintFilter,
} from "../api/admin";
import type { ComplaintState } from "../domain/generated";
import { hrefFor } from "../router";
import { dateTime, relative } from "../ui/format";
import { EmptyState, ErrorPanel, Loading, ScreenHead, StatePill, Tabs } from "../ui/primitives";
import { describeError, useEndpoint } from "../ui/useEndpoint";

const FILTERS: ReadonlyArray<{ value: ComplaintFilter; label: string }> = [
  { value: "OPEN", label: "Open" },
  { value: "IN_REVIEW", label: "In review" },
  { value: "RESOLVED", label: "Resolved" },
  { value: "ALL", label: "All" },
];

/** The states an admin may move a complaint *to*, with what each one means. */
const ACTIONS: ReadonlyArray<{ state: ComplaintState; label: string; needsResponse: boolean }> = [
  { state: "IN_REVIEW", label: "Start reviewing", needsResponse: false },
  { state: "RESOLVED", label: "Resolve", needsResponse: true },
  { state: "DISMISSED", label: "Dismiss", needsResponse: true },
];

export function ComplaintsScreen() {
  const [filter, setFilter] = useState<ComplaintFilter>("OPEN");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const { load, refresh } = useEndpoint(useCallback(() => fetchComplaints(filter), [filter]));

  const move = async (id: string, state: ComplaintState, response: string) => {
    setBusyId(id);
    setActionError(null);
    try {
      await setComplaintState(id, state, response);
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
        title="Complaints"
        subtitle={
          load.status === "ready"
            ? `${load.data.length} ${load.data.length === 1 ? "complaint" : "complaints"}`
            : undefined
        }
      >
        <button type="button" className="secondary" onClick={() => void refresh()}>
          Refresh
        </button>
      </ScreenHead>

      <Tabs options={FILTERS} active={filter} onChange={setFilter} />

      {actionError && <ErrorPanel message={actionError} />}
      {load.status === "loading" && <Loading />}
      {load.status === "error" && (
        <ErrorPanel message={load.message} onRetry={() => void refresh()} />
      )}

      {load.status === "ready" &&
        (load.data.length === 0 ? (
          <EmptyState
            title="Nothing here"
            description={
              filter === "OPEN"
                ? "New complaints from students and drivers land on this tab."
                : undefined
            }
          />
        ) : (
          load.data.map((complaint) => (
            <ComplaintCard
              key={complaint.id}
              complaint={complaint}
              busy={busyId === complaint.id}
              onMove={(state, response) => void move(complaint.id, state, response)}
            />
          ))
        ))}
    </>
  );
}

function ComplaintCard({
  complaint,
  busy,
  onMove,
}: {
  complaint: Complaint;
  busy: boolean;
  onMove: (state: ComplaintState, response: string) => void;
}) {
  const [pending, setPending] = useState<ComplaintState | null>(null);
  const [response, setResponse] = useState("");

  const available = ACTIONS.filter((action) =>
    complaint.allowed_transitions.includes(action.state),
  );
  const chosen = available.find((action) => action.state === pending) ?? null;

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    if (!chosen) return;
    if (chosen.needsResponse && !response.trim()) return;
    onMove(chosen.state, response.trim());
    setPending(null);
    setResponse("");
  };

  return (
    <article className="complaint-card">
      <header>
        <div>
          <h3>{complaint.subject}</h3>
          <p className="muted">
            <span className="mono">#{complaint.reference}</span> · {complaint.raised_by_name} (
            {complaint.raised_by_role.toLowerCase()}) · {relative(complaint.created_at)}
          </p>
        </div>
        <StatePill state={complaint.state} label={complaint.state_label} />
      </header>

      <p className="complaint-body">{complaint.description}</p>

      <dl className="facts">
        <div className="fact">
          <dt>Raised</dt>
          <dd>{dateTime(complaint.created_at)}</dd>
        </div>
        <div className="fact">
          <dt>Contact</dt>
          <dd className="mono">{complaint.raised_by_phone}</dd>
        </div>
        <div className="fact">
          <dt>Ride</dt>
          <dd>
            {complaint.ride_id ? (
              <>
                <a href={hrefFor("rides", complaint.ride_id)}>{complaint.ride_summary}</a>
                {complaint.ride_state && (
                  <>
                    {" "}
                    <StatePill state={complaint.ride_state} />
                  </>
                )}
              </>
            ) : (
              <span className="muted">Not about a specific ride</span>
            )}
          </dd>
        </div>
        {complaint.resolved_at && (
          <div className="fact">
            <dt>Closed</dt>
            <dd>{dateTime(complaint.resolved_at)}</dd>
          </div>
        )}
      </dl>

      {complaint.admin_response && (
        <div className="admin-response">
          <strong>Admin response</strong>
          <p>{complaint.admin_response}</p>
          {complaint.handled_by_name && (
            <p className="muted small">— {complaint.handled_by_name}</p>
          )}
        </div>
      )}

      {available.length > 0 && (
        <footer>
          {chosen ? (
            <form onSubmit={submit} className="reject-form">
              <label htmlFor={`response-${complaint.id}`}>
                {chosen.needsResponse
                  ? "Response — the person who complained will see this"
                  : "Optional note"}
              </label>
              <textarea
                id={`response-${complaint.id}`}
                value={response}
                onChange={(event) => setResponse(event.target.value)}
                rows={3}
                placeholder="We have spoken to the driver about the route taken."
                required={chosen.needsResponse}
              />
              <div className="row">
                <button
                  type="submit"
                  className={chosen.state === "DISMISSED" ? "danger" : ""}
                  disabled={busy || (chosen.needsResponse && !response.trim())}
                >
                  {busy ? "Working…" : chosen.label}
                </button>
                <button
                  type="button"
                  className="secondary"
                  onClick={() => setPending(null)}
                  disabled={busy}
                >
                  Cancel
                </button>
              </div>
            </form>
          ) : (
            <div className="row">
              {available.map((action) => (
                <button
                  key={action.state}
                  type="button"
                  className={action.state === "IN_REVIEW" ? "" : "secondary"}
                  onClick={() => setPending(action.state)}
                  disabled={busy}
                >
                  {action.label}
                </button>
              ))}
            </div>
          )}
        </footer>
      )}
    </article>
  );
}
