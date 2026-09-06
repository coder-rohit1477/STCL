/** The student's own identity.
 *
 * Read-only: editing a profile is not part of this phase, and the screen says
 * so rather than showing controls that would fail.
 */

import { useCallback } from "react";
import { fetchStudentProfile } from "../../api/student";
import { dateTime } from "../../ui/format";
import { ErrorPanel, Facts, Loading, ScreenHead, StaleBanner, StatePill } from "../../ui/primitives";
import { useEndpoint } from "../../ui/useEndpoint";
import { weekdayLine } from "../../ui/studentView";

export function StudentProfileScreen() {
  const { load, staleError, refresh } = useEndpoint(useCallback(() => fetchStudentProfile(), []));

  if (load.status === "loading") return <Loading />;
  if (load.status === "error") return <ErrorPanel message={load.message} onRetry={refresh} />;

  const me = load.data;

  return (
    <>
      <ScreenHead title="My profile" subtitle="Your details as the university holds them." />
      {staleError && <StaleBanner message={staleError} onRetry={refresh} />}

      <div className="panel">
        <Facts
          rows={[
            { term: "Name", value: me.full_name },
            { term: "University ID", value: <span className="mono">{me.university_id}</span> },
            { term: "College", value: me.college_name || "—" },
            { term: "Phone", value: <span className="mono">{me.phone}</span> },
            { term: "Email", value: me.email || "—" },
            { term: "Pickup address", value: me.home_address || "—" },
            {
              term: "Status",
              value: (
                <StatePill state={me.verification_state} label={me.verification_state_label} />
              ),
            },
            { term: "Commute days", value: weekdayLine(me.commute_weekdays) },
            {
              term: "Schedule",
              value:
                me.commute_weekdays_source === "STUDENT"
                  ? "Set for you individually"
                  : "Standard college timetable",
            },
            { term: "Member since", value: dateTime(me.created_at) },
          ]}
        />
      </div>

      <p className="muted small pad">
        Need something changed? Contact the transport office — profiles are not editable here.
      </p>
    </>
  );
}
