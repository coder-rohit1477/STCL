/** The small set of pieces every screen is built from.
 *
 * Kept deliberately few: a stat tile, a state pill, a table, and the three
 * things a data screen always needs — loading, empty and error. Seven screens
 * sharing four components is why none of them had to grow their own layout.
 */

import type { ReactNode } from "react";

// --- Loading, empty, error --------------------------------------------------

export function Loading({ label = "Loading…" }: { label?: string }) {
  return <p className="muted pad">{label}</p>;
}

export function ErrorPanel({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="panel panel-error">
      <p className="error">{message}</p>
      {onRetry && (
        <button type="button" className="secondary" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  );
}

/** A re-read failed, but the data on screen is still the last good read.
 *
 * Deliberately a strip above the data rather than a panel replacing it: an admin
 * mid-demo should keep the figures they were reading and be told they are stale,
 * not lose the screen to one network blip. See `reduceFailure`. */
export function StaleBanner({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="stale-banner" role="status">
      <span>
        <strong>Showing the last successful read.</strong> {message}
      </span>
      {onRetry && (
        <button type="button" className="secondary small-button" onClick={onRetry}>
          Retry now
        </button>
      )}
    </div>
  );
}

export function EmptyState({ title, description }: { title: string; description?: string }) {
  return (
    <div className="panel empty">
      <strong>{title}</strong>
      {description && <p className="muted">{description}</p>}
    </div>
  );
}

// --- Stat tiles -------------------------------------------------------------

export function StatGrid({ children }: { children: ReactNode }) {
  return <div className="stat-grid">{children}</div>;
}

export function StatTile({
  label,
  value,
  hint,
  tone = "default",
}: {
  label: string;
  value: string | number;
  hint?: string;
  tone?: "default" | "ok" | "warn" | "alert";
}) {
  return (
    <div className={`stat stat-${tone}`}>
      <span className="stat-label">{label}</span>
      <span className="stat-value">{value}</span>
      {hint && <span className="stat-hint">{hint}</span>}
    </div>
  );
}

// --- State pills ------------------------------------------------------------

/** A coloured label for a state value. The class carries the colour, so a new
 *  contract state renders in the neutral default rather than breaking. */
export function StatePill({ state, label }: { state: string; label?: string }) {
  return (
    <span className={`pill pill-${state.toLowerCase()}`}>{label ?? state.replace(/_/g, " ")}</span>
  );
}

// --- Filter tabs ------------------------------------------------------------

export function Tabs<T extends string>({
  options,
  active,
  onChange,
}: {
  options: ReadonlyArray<{ value: T; label: string; count?: number }>;
  active: T;
  onChange: (value: T) => void;
}) {
  return (
    <div className="tabs" role="tablist">
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          role="tab"
          aria-selected={option.value === active}
          className={option.value === active ? "tab tab-active" : "tab"}
          onClick={() => onChange(option.value)}
        >
          {option.label}
          {option.count !== undefined && <span className="tab-count">{option.count}</span>}
        </button>
      ))}
    </div>
  );
}

// --- Tables -----------------------------------------------------------------

export function Table({
  headers,
  children,
}: {
  headers: readonly string[];
  children: ReactNode;
}) {
  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            {headers.map((header) => (
              <th key={header}>{header}</th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

// --- Definition lists -------------------------------------------------------

/** One term/value row. An object rather than a tuple so a value can be JSX
 *  without sitting inside a nested array literal, which reads as an unkeyed
 *  list to both a linter and a reader. */
export interface Fact {
  term: string;
  value: ReactNode;
}

export function Facts({ rows }: { rows: readonly Fact[] }) {
  return (
    <dl className="facts">
      {rows.map((row) => (
        <div key={row.term} className="fact">
          <dt>{row.term}</dt>
          <dd>{row.value}</dd>
        </div>
      ))}
    </dl>
  );
}

// --- Screen header ----------------------------------------------------------

export function ScreenHead({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle?: string;
  children?: ReactNode;
}) {
  return (
    <header className="screen-head">
      <div>
        <h2>{title}</h2>
        {subtitle && <p className="muted">{subtitle}</p>}
      </div>
      {children && <div className="screen-actions">{children}</div>}
    </header>
  );
}
