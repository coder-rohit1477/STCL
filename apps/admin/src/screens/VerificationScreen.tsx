/** Driver verification — the queue, and the two decisions.
 *
 * One card per driver waiting on a review, with the three documents the SRS
 * asks for: licence, government ID and the vehicle RC. Approve and Reject both
 * go to the backend; nothing is decided in this component, and a driver's state
 * is never changed locally.
 *
 * Where a scan was not attached, the card says so rather than showing an empty
 * frame — the backend reports `has_file` honestly and this screen repeats it.
 */

import { useCallback, useState } from "react";
import {
  approveDriver,
  fetchVerificationQueue,
  rejectDriver,
  type Driver,
  type ReviewableDocument,
} from "../api/admin";
import { dash, dateTime, relative } from "../ui/format";
import {
  EmptyState,
  ErrorPanel,
  Facts,
  Loading,
  ScreenHead,
  StaleBanner,
  StatePill,
} from "../ui/primitives";
import { describeError, useEndpoint } from "../ui/useEndpoint";

/** The queue re-reads on a timer so a second admin's approval is not invisible. */
const POLL_MS = 20_000;

export function VerificationScreen() {
  const { load, staleError, refresh } = useEndpoint(
    useCallback(() => fetchVerificationQueue(), []),
    POLL_MS,
  );
  const [busyId, setBusyId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const act = async (id: string, action: () => Promise<Driver>) => {
    setBusyId(id);
    setActionError(null);
    try {
      await action();
      await refresh();
    } catch (caught: unknown) {
      setActionError(describeError(caught));
    } finally {
      setBusyId(null);
    }
  };

  if (load.status === "loading") return <Loading label="Reading the verification queue…" />;
  if (load.status === "error") {
    return <ErrorPanel message={load.message} onRetry={() => void refresh()} />;
  }

  const queue = load.data;

  return (
    <>
      <ScreenHead
        title="Driver verification"
        subtitle={
          queue.length === 0
            ? "Nothing waiting on a review"
            : `${queue.length} ${queue.length === 1 ? "driver" : "drivers"} awaiting a decision`
        }
      >
        <button type="button" className="secondary" onClick={() => void refresh()}>
          Refresh
        </button>
      </ScreenHead>

      {actionError && <ErrorPanel message={actionError} />}
      {staleError && <StaleBanner message={staleError} onRetry={() => void refresh()} />}

      {queue.length === 0 ? (
        <EmptyState
          title="The queue is clear"
          description="A driver appears here once they submit their documents. Drivers who have registered but submitted nothing are waiting on themselves, not on you — find them under Drivers."
        />
      ) : (
        queue.map((driver) => (
          <ReviewCard
            key={driver.id}
            driver={driver}
            busy={busyId === driver.id}
            onApprove={() => void act(driver.id, () => approveDriver(driver.id))}
            onReject={(reason) => void act(driver.id, () => rejectDriver(driver.id, reason))}
          />
        ))
      )}

      <p className="muted footnote">
        A driver cannot go online, appear in dispatch or accept a ride until they
        are verified — the backend refuses it, not this panel.
      </p>
    </>
  );
}

function ReviewCard({
  driver,
  busy,
  onApprove,
  onReject,
}: {
  driver: Driver;
  busy: boolean;
  onApprove: () => void;
  onReject: (reason: string) => void;
}) {
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");

  const submitRejection = (event: React.FormEvent) => {
    event.preventDefault();
    if (!reason.trim()) return;
    onReject(reason.trim());
    setRejecting(false);
    setReason("");
  };

  return (
    <article className="review-card">
      <header>
        <div>
          <h3>{driver.full_name}</h3>
          <p className="muted">
            {driver.phone} · submitted {relative(driver.documents_submitted_at)}
          </p>
        </div>
        <StatePill state={driver.verification_state} label={driver.verification_state_label} />
      </header>

      <div className="documents">
        {driver.documents.map((document) => (
          <DocumentCard key={document.kind} document={document} />
        ))}
      </div>

      {driver.vehicle ? (
        <Facts
          rows={[
            {
              term: "Vehicle",
              value: `${driver.vehicle.make} ${driver.vehicle.model}${
                driver.vehicle.colour ? `, ${driver.vehicle.colour}` : ""
              }`,
            },
            { term: "Seats", value: String(driver.vehicle.seat_capacity) },
            { term: "Registered", value: dateTime(driver.created_at) },
          ]}
        />
      ) : (
        <p className="muted">
          No vehicle registered yet. Approving verifies the licence and ID; the RC
          is verified with whichever vehicle the driver registers.
        </p>
      )}

      {driver.rejection_reason && (
        <p className="muted">
          Previously rejected: <em>{driver.rejection_reason}</em>
        </p>
      )}

      <footer>
        {rejecting ? (
          <form onSubmit={submitRejection} className="reject-form">
            <label htmlFor={`reason-${driver.id}`}>Why can this not be approved?</label>
            <textarea
              id={`reason-${driver.id}`}
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              rows={2}
              placeholder="The licence photograph is unreadable."
              required
            />
            <div className="row">
              <button type="submit" className="danger" disabled={busy || !reason.trim()}>
                {busy ? "Working…" : "Confirm rejection"}
              </button>
              <button
                type="button"
                className="secondary"
                onClick={() => setRejecting(false)}
                disabled={busy}
              >
                Cancel
              </button>
            </div>
            <p className="muted">
              The driver sees this reason and can fix the problem and resubmit.
            </p>
          </form>
        ) : (
          <div className="row">
            <button type="button" onClick={onApprove} disabled={busy}>
              {busy ? "Working…" : "Approve"}
            </button>
            <button
              type="button"
              className="secondary"
              onClick={() => setRejecting(true)}
              disabled={busy}
            >
              Reject
            </button>
          </div>
        )}
      </footer>
    </article>
  );
}

function DocumentCard({ document }: { document: ReviewableDocument }) {
  return (
    <div className="document">
      <span className="document-label">{document.label}</span>
      <span className="document-reference">{dash(document.reference)}</span>
      {document.has_file && document.file_url ? (
        <a href={document.file_url} target="_blank" rel="noreferrer">
          Open scan ↗
        </a>
      ) : (
        <span className="muted">
          {document.has_reference ? "Number declared, no scan attached" : "Not provided"}
        </span>
      )}
    </div>
  );
}
