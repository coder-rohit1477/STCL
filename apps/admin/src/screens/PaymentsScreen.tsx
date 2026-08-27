/** The payment ledger — read-only, and the smallest screen here on purpose.
 *
 * There is no admin endpoint that creates, refunds or re-states a payment. A
 * payment reaches PAID only by presenting a signature the server verifies, and
 * no amount of admin authority substitutes for one. So this screen shows what
 * happened and offers nothing to change it.
 */

import { useCallback, useState } from "react";
import { fetchPayments } from "../api/admin";
import type { PaymentState } from "../domain/generated";
import { dash, dateTime, rupees } from "../ui/format";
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

type Filter = PaymentState | "ALL";

const FILTERS: ReadonlyArray<{ value: Filter; label: string }> = [
  { value: "ALL", label: "All" },
  { value: "PAID", label: "Paid" },
  { value: "PENDING", label: "Pending" },
  { value: "FAILED", label: "Failed" },
  { value: "REFUNDED", label: "Refunded" },
];

const HEADERS = ["Reference", "Student", "Settles", "Amount", "Method", "State", "When"] as const;

export function PaymentsScreen() {
  const [filter, setFilter] = useState<Filter>("ALL");

  const { load, refresh } = useEndpoint(
    useCallback(() => fetchPayments(filter === "ALL" ? undefined : filter), [filter]),
  );

  return (
    <>
      <ScreenHead
        title="Payments"
        subtitle="Read-only ledger. An admin cannot mark a payment paid."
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
          <EmptyState title="No payments in that state" />
        ) : (
          <Table headers={HEADERS}>
            {load.data.map((payment) => (
              <tr key={payment.id}>
                <td className="mono">{payment.reference}</td>
                <td>{payment.student_name}</td>
                <td>
                  {payment.settles === "RIDE" ? (
                    <>
                      Ride
                      {payment.ride_summary && (
                        <div className="muted small">{payment.ride_summary}</div>
                      )}
                    </>
                  ) : (
                    "Monthly plan"
                  )}
                </td>
                <td className="numeric">{rupees(payment.amount)}</td>
                <td>{payment.method_label}</td>
                <td>
                  <StatePill state={payment.state} label={payment.state_label} />
                  {payment.failure_reason && (
                    <div className="muted small">{dash(payment.failure_reason)}</div>
                  )}
                </td>
                <td>{dateTime(payment.paid_at ?? payment.created_at)}</td>
              </tr>
            ))}
          </Table>
        ))}

      <p className="muted footnote">
        Every transaction here is a <strong>sandbox</strong> payment — the gateway
        is in test mode and no real money has moved. Card numbers and CVVs are
        never stored; the ledger holds an order id, a payment id and an outcome.
      </p>
    </>
  );
}
