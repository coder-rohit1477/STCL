/** Monthly fee statements, exactly as the backend calculated and stored them.
 *
 * Nothing on this screen is worked out here. The payable amount, the reduction
 * rate, which rules fired and why, and the thresholds they were tested against
 * are all read from the persisted statement. If the backend and this screen
 * ever disagreed, the backend would be right — so the screen does not get a
 * chance to disagree.
 *
 * A missing amount reads as unavailable rather than as zero. Telling a student
 * they owe nothing when the truth is that we do not know would be worse than
 * saying nothing at all.
 */

import { useCallback } from "react";
import type { FeeStatement } from "../../api/student";
import { fetchStudentFees } from "../../api/student";
import { dateTime } from "../../ui/format";
import {
  EmptyState,
  ErrorPanel,
  Facts,
  Loading,
  ScreenHead,
  StaleBanner,
  StatePill,
  Table,
} from "../../ui/primitives";
import { useEndpoint } from "../../ui/useEndpoint";
import { formatAmount, monthName, ratePercent, ruleRows } from "../../ui/studentView";
import { PayFee } from "./PayFee";

export function StudentFeesScreen() {
  const { load, staleError, refresh } = useEndpoint(useCallback(() => fetchStudentFees(), []));

  if (load.status === "loading") return <Loading />;
  if (load.status === "error") return <ErrorPanel message={load.message} onRetry={refresh} />;

  const statements = load.data;

  return (
    <>
      <ScreenHead
        title="Monthly fees"
        subtitle="What you owe each month, and how it was worked out."
      />
      {staleError && <StaleBanner message={staleError} onRetry={refresh} />}

      {statements.length === 0 ? (
        <EmptyState
          title="No statements yet"
          description="Your monthly commute fee will appear here once the first statement is prepared."
        />
      ) : (
        statements.map((statement) => (
          <StatementCard key={statement.id} statement={statement} onSettled={refresh} />
        ))
      )}
    </>
  );
}

function StatementCard({
  statement,
  onSettled,
}: {
  statement: FeeStatement;
  onSettled: () => void;
}) {
  const { breakdown } = statement;
  const rules = ruleRows(breakdown);

  return (
    <div className="panel statement">
      <header className="statement-head">
        <div>
          <h3>{monthName(statement.period_year, statement.period_month)}</h3>
          <p className="muted small">
            {statement.is_paid ? "Paid" : "Outstanding"}
            {statement.computed_at ? ` · calculated ${dateTime(statement.computed_at)}` : ""}
          </p>
        </div>
        <div className="statement-amount">
          <span className="statement-payable">{formatAmount(statement.payable_amount)}</span>
          {statement.is_reduced && (
            <span className="muted small">
              reduced by {ratePercent(statement.reduction_rate)} —{" "}
              {statement.reduction_reason_label}
            </span>
          )}
        </div>
      </header>

      <PayFee statement={statement} onSettled={onSettled} />

      <Facts
        rows={[
          { term: "Standard monthly fee", value: formatAmount(statement.base_fee) },
          { term: "Reduction applied", value: ratePercent(statement.reduction_rate) },
          { term: "Amount payable", value: formatAmount(statement.payable_amount) },
        ]}
      />

      <h4>How this was worked out</h4>
      <Facts
        rows={[
          {
            term: "Days you were due to travel",
            value: breakdown.schedule.scheduled_commute_days ?? "—",
          },
          {
            term: "Days you missed",
            value: breakdown.absences.missed_commute_days ?? "—",
          },
          {
            term: "Longest unbroken absence",
            value:
              breakdown.absences.longest_run_commute_days === null
                ? "—"
                : `${breakdown.absences.longest_run_commute_days} commute days (limit ${breakdown.absences.threshold_commute_days ?? "—"})`,
          },
          {
            term: "College holidays",
            value:
              breakdown.college_holidays.calendar_days === null
                ? "—"
                : `${breakdown.college_holidays.calendar_days} days (limit ${breakdown.college_holidays.threshold_days ?? "—"})`,
          },
        ]}
      />

      {rules.length > 0 && (
        <Table headers={["Rule", "Applied", "Reduction", "Why"]}>
          {rules.map((rule, index) => (
            <tr key={rule.code ?? `rule-${index}`}>
              <td>{rule.code ?? "—"}</td>
              <td>{rule.fired ? "Yes" : "No"}</td>
              <td className="numeric">{ratePercent(rule.rate)}</td>
              <td className="muted">{rule.because ?? "—"}</td>
            </tr>
          ))}
        </Table>
      )}

      {statement.payments.length > 0 ? (
        <>
          <h4>Payments</h4>
          <Table headers={["Reference", "Amount", "Method", "Status", "Date"]}>
            {statement.payments.map((payment) => (
              <tr key={payment.id}>
                <td className="mono">{payment.reference}</td>
                <td className="numeric">{formatAmount(payment.amount)}</td>
                <td>{payment.method_label}</td>
                <td>
                  <StatePill state={payment.state} label={payment.state_label} />
                  {payment.is_sandbox && <span className="muted small"> demo</span>}
                </td>
                <td>{dateTime(payment.paid_at ?? payment.created_at)}</td>
              </tr>
            ))}
          </Table>
        </>
      ) : (
        <p className="muted small">No payments recorded against this statement.</p>
      )}

      {breakdown.absences.ranges.length > 0 && (
        <p className="muted small">
          Absence recorded:{" "}
          {breakdown.absences.ranges
            .map((range) => `${range.start ?? "—"} to ${range.end ?? "—"}`)
            .join(", ")}
        </p>
      )}
      {breakdown.college_holidays.ranges.length > 0 && (
        <p className="muted small">
          College closed:{" "}
          {breakdown.college_holidays.ranges
            .map((range) => `${range.name ?? "Holiday"} (${range.start ?? "—"} to ${range.end ?? "—"})`)
            .join(", ")}
        </p>
      )}
    </div>
  );
}
