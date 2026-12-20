/** Display formatting. One place, so two screens never disagree about a date. */

/** Rupees from the decimal *string* the API sends. Never re-rounds an amount. */
export function rupees(amount: string | null | undefined): string {
  if (amount === null || amount === undefined || amount === "") return "—";
  const value = Number(amount);
  if (Number.isNaN(value)) return `₹${amount}`;
  return `₹${value.toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

/** Whole rupees, for a dashboard tile where the paise are noise. */
export function rupeesShort(amount: string | null | undefined): string {
  if (amount === null || amount === undefined || amount === "") return "₹0";
  const value = Number(amount);
  if (Number.isNaN(value)) return `₹${amount}`;
  return `₹${Math.round(value).toLocaleString("en-IN")}`;
}

export function dateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function timeOnly(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleTimeString("en-IN", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

/** "3 min ago" — how stale a queue is, at a glance. */
export function relative(iso: string | null | undefined): string {
  if (!iso) return "—";
  const seconds = Math.round((Date.now() - new Date(iso).getTime()) / 1000);
  if (seconds < 60) return "just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  return `${Math.round(hours / 24)} d ago`;
}

export function kilometres(value: string | null | undefined): string {
  if (value === null || value === undefined) return "—";
  const number = Number(value);
  return Number.isNaN(number) ? `${value} km` : `${number.toFixed(1)} km`;
}

export function minutes(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return `${value} min`;
}

export function dash(value: string | null | undefined): string {
  return value === null || value === undefined || value === "" ? "—" : value;
}

/** An average rating with how many it rests on: "4.50 (2)", or a dash for none.
 *  The count matters: one 1-star rating is not a pattern. */
export function ratingWithCount(average: string | null | undefined, count: number): string {
  if (!average || count === 0) return "—";
  return `${average} (${count})`;
}
