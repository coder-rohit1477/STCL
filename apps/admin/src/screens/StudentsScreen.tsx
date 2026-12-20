/** The student register. A read-only list, searchable. */

import { useCallback, useState } from "react";
import { fetchStudents } from "../api/admin";
import { dateTime, ratingWithCount } from "../ui/format";
import {
  EmptyState,
  ErrorPanel,
  Loading,
  ScreenHead,
  StatePill,
  Table,
} from "../ui/primitives";
import { useEndpoint } from "../ui/useEndpoint";

const HEADERS = [
  "Student",
  "University ID",
  "Phone",
  "Verification",
  "Rides",
  "Guardians",
  "Rated by drivers",
  "Joined",
] as const;

export function StudentsScreen() {
  const [query, setQuery] = useState("");
  const [applied, setApplied] = useState("");

  const { load, refresh } = useEndpoint(
    useCallback(() => fetchStudents(applied), [applied]),
  );

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    setApplied(query.trim());
  };

  return (
    <>
      <ScreenHead
        title="Students"
        subtitle={
          load.status === "ready"
            ? `${load.data.length} ${load.data.length === 1 ? "student" : "students"}`
            : undefined
        }
      >
        <form onSubmit={submit} className="search">
          <input
            aria-label="Search students"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Name, phone or university ID"
          />
          <button type="submit" className="secondary">
            Search
          </button>
        </form>
      </ScreenHead>

      {load.status === "loading" && <Loading />}
      {load.status === "error" && (
        <ErrorPanel message={load.message} onRetry={() => void refresh()} />
      )}

      {load.status === "ready" &&
        (load.data.length === 0 ? (
          <EmptyState
            title={applied ? "No student matched that search" : "No students yet"}
            description={applied ? "Try a different name, phone or ID." : undefined}
          />
        ) : (
          <Table headers={HEADERS}>
            {load.data.map((student) => (
              <tr key={student.id}>
                <td>
                  <strong>{student.full_name}</strong>
                  {student.college_name && (
                    <div className="muted small">{student.college_name}</div>
                  )}
                </td>
                <td className="mono">{student.university_id}</td>
                <td className="mono">{student.phone}</td>
                <td>
                  <StatePill
                    state={student.verification_state}
                    label={student.verification_state_label}
                  />
                </td>
                <td className="numeric">{student.ride_count}</td>
                <td className="numeric">{student.guardian_count}</td>
                <td className="numeric">
                  {ratingWithCount(student.average_rating, student.ratings_count)}
                </td>
                <td>{dateTime(student.created_at)}</td>
              </tr>
            ))}
          </Table>
        ))}

      <p className="muted footnote">
        Read-only. Student verification is anchored to the university ID and is
        not part of the admin document-review flow, which covers drivers.
        {load.status === "ready" && load.data.some((row) => !row.is_active)
          ? " Deactivated accounts stay listed for audit."
          : ""}
      </p>
    </>
  );
}