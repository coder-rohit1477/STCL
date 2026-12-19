"""The commute demonstration dataset: who lives where, who drives, what is owed.

This module holds the **fixture** — a fixed table of students, cab drivers,
college holidays and absences — and the steps that turn it into rows. It exists
because `seed_demo` was already 900 lines of ride, payment and safety fixtures,
and because commute data belongs to the commute app.

What this module does not do
----------------------------
It writes **no** `PickupCluster`, `CabAssignment`, `StudentAssignment` or
`MonthlyFeeStatement` row. Those come from `assignment.recompute()` and
`billing.recompute_month()` — the same functions the management commands call.
The seeder places students and cabs and then asks the real pipeline what the
answer is.

That is the whole reason the invariants hold. A seeder that wrote rosters
directly could write one that breaks the 6 km rule or overfills a cab; this one
cannot express such a thing, because it never gets to choose. `seed_commute`
runs `assignment.verify()` afterwards and raises if anything is wrong, so a bad
fixture fails the seed loudly instead of shipping a wrong demo.

Determinism
-----------
Every coordinate, name, identifier, score and date offset below is a literal or
a pure function of one. Nothing reads a clock, a random source or a database
ordering. Two `seed_demo --reset` runs produce the same clustering fingerprint
and the same fee amounts, and `test_seed_demo_reset` asserts exactly that.

The one input that is not a literal is the **reference month** for fees, which
`seed_demo` resolves once from the clock — or from `--fees-month` — and passes
in. That is the same posture `StudentCurrentFeeView` already takes: the API layer
may read a clock, the fee engine may not.

Geography
---------
Six real Jaipur neighbourhoods, chosen so that **no two are closer than 8.4 km**.
Every resident sits within about 0.9 km of their neighbourhood's centre, so the
closest possible cross-neighbourhood pair is still over 6 km apart and grouping
can never partially merge two of them. That is what makes the resulting roster
legible: one neighbourhood, one cab.

Five neighbourhoods are tight (about 1.5 km across). The sixth — the Mansarovar
corridor — is deliberately **4.16 km across**: a genuinely spread group that the
6 km rule permits, so the demonstration shows a real number against a real limit
rather than a rule that never has to decide anything.

Two students are deliberately left without a seat, one for each reason the
pipeline can give: a resident of Chomu, 25 km from anyone else, who forms a
group of one that the six cabs are all too busy to serve; and a student whose
address was never geocoded. Both appear by name in the run's `unassigned` list.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

#: Offsets from a neighbourhood centre, in thousandths of a degree — about
#: 111 m of latitude and 99 m of longitude each. Nine slots, applied in order,
#: which puts every resident within roughly 0.9 km of the centre.
_OFFSETS = ((0, 0), (6, 0), (-6, 0), (0, 7), (0, -7), (5, 5), (-5, -5), (5, -5), (-5, 5))

_MILLI = Decimal(1000)
_DEGREES = Decimal("0.000001")


def _place(latitude: str, longitude: str, index: int) -> tuple[Decimal, Decimal]:
    """The `index`-th residence around a neighbourhood centre."""
    north, east = _OFFSETS[index]
    return (
        (Decimal(latitude) + Decimal(north) / _MILLI).quantize(_DEGREES),
        (Decimal(longitude) + Decimal(east) / _MILLI).quantize(_DEGREES),
    )


# ---------------------------------------------------------------- the fixture


@dataclass(frozen=True)
class Resident:
    """One student in the commute roster.

    `existing` marks the three accounts the rest of the demonstration already
    depends on — Sarah Sharma, Priya Nair and Arjun Mehta. They are *placed* on
    the map, never re-created, so their phone, university id, guardian, rides,
    payments and complaints all survive untouched.
    """

    phone: str
    full_name: str
    university_id: str
    existing: bool = False


@dataclass(frozen=True)
class Neighbourhood:
    """A pickup area: where it is, who lives there, and what to call it."""

    name: str
    home_address: str
    residents: tuple[Resident, ...]
    #: Explicit coordinates, one per resident. `None` means "spread the
    #: residents around `centre` using `_OFFSETS`".
    centre: tuple[str, str] | None = None
    points: tuple[tuple[str, str], ...] | None = None

    def coordinates(self, index: int) -> tuple[Decimal, Decimal]:
        """Where the `index`-th resident lives.

        Explicit `points` win where a neighbourhood's shape matters — the
        Mansarovar corridor is a line, not a blob — otherwise residents are
        spread around `centre` by the shared offset table.
        """
        if self.points is not None:
            latitude, longitude = self.points[index]
            return Decimal(latitude), Decimal(longitude)
        centre = self.centre or ("0", "0")
        return _place(centre[0], centre[1], index)


def _new(index: int, full_name: str) -> Resident:
    """A student this dataset introduces. Ids and phones run in one sequence."""
    return Resident(
        phone=f"+9190000200{index:02d}",
        full_name=full_name,
        university_id=f"MUJ242702{index:04d}",
    )


#: Sarah Sharma — the account the whole mentor demo signs in as.
SARAH = Resident("+919000000101", "Sarah Sharma", "MUJ2427010101", existing=True)
#: Priya Nair and Arjun Mehta — the other two accounts that already exist.
PRIYA = Resident("+919000000808", "Priya Nair", "MUJ2427010808", existing=True)
ARJUN = Resident("+919000000909", "Arjun Mehta", "MUJ2427010909", existing=True)


NEIGHBOURHOODS: tuple[Neighbourhood, ...] = (
    Neighbourhood(
        name="Bhankrota (Ajmer Road)",
        home_address="Bhankrota, Ajmer Road, Jaipur",
        centre=("26.870000", "75.670000"),
        residents=(
            _new(1, "Aditya Rathore"),
            _new(2, "Neha Chaudhary"),
            _new(3, "Rohan Saini"),
            _new(4, "Kavya Agarwal"),
            _new(5, "Siddharth Jain"),
            _new(6, "Ananya Bhargava"),
            _new(7, "Karan Meena"),
            _new(8, "Ishita Vyas"),
            _new(9, "Nikhil Chouhan"),
        ),
    ),
    Neighbourhood(
        name="Vaishali Nagar",
        home_address="Vaishali Nagar, Jaipur",
        centre=("26.909700", "75.742500"),
        residents=(
            SARAH,
            _new(10, "Riya Malhotra"),
            _new(11, "Aryan Kapoor"),
            _new(12, "Shreya Goyal"),
            _new(13, "Harsh Vardhan"),
            _new(14, "Pooja Tiwari"),
            _new(15, "Devansh Mittal"),
            _new(16, "Tanvi Sethi"),
        ),
    ),
    Neighbourhood(
        name="Malviya Nagar",
        home_address="Malviya Nagar, Jaipur",
        centre=("26.853500", "75.805000"),
        residents=(
            PRIYA,
            _new(17, "Rahul Bansal"),
            _new(18, "Meghna Iyer"),
            _new(19, "Aakash Purohit"),
            _new(20, "Sanya Kothari"),
            _new(21, "Yash Dubey"),
            _new(22, "Ritika Nagar"),
        ),
    ),
    Neighbourhood(
        name="Amer Road",
        home_address="Amer Road, Jaipur",
        centre=("26.985500", "75.851300"),
        residents=(
            _new(23, "Kabir Ahuja"),
            _new(24, "Diya Ranawat"),
            _new(25, "Varun Shekhawat"),
            _new(26, "Naina Joshi"),
            _new(27, "Om Prakash Sharma"),
            _new(28, "Aditi Bhatt"),
            _new(29, "Mohit Solanki"),
        ),
    ),
    # The wide one. Seven homes strung along about 4.2 km of the Mansarovar
    # corridor — under the 6 km limit, but far enough that the figure on screen
    # means something.
    Neighbourhood(
        name="Mansarovar corridor",
        home_address="Mansarovar, Jaipur",
        points=(
            ("26.847000", "75.741000"),
            ("26.838000", "75.744000"),
            ("26.844000", "75.749000"),
            ("26.850000", "75.754000"),
            ("26.856000", "75.759000"),
            ("26.862000", "75.764000"),
            ("26.868000", "75.769000"),
        ),
        residents=(
            ARJUN,
            _new(30, "Simran Kaur"),
            _new(31, "Abhay Trivedi"),
            _new(32, "Nidhi Parikh"),
            _new(33, "Rajat Khandelwal"),
            _new(34, "Priyanka Soni"),
            _new(35, "Gaurav Pareek"),
        ),
    ),
    Neighbourhood(
        name="Jamdoli (Agra Road)",
        home_address="Jamdoli, Agra Road, Jaipur",
        centre=("26.865000", "75.900000"),
        residents=(
            _new(36, "Sameer Ansari"),
            _new(37, "Lavanya Rao"),
            _new(38, "Dhruv Maheshwari"),
            _new(39, "Aisha Khan"),
            _new(40, "Tushar Sisodia"),
            _new(41, "Bhavya Gupta"),
        ),
    ),
    # A group of one, 25 km from every other student. Grouping places them
    # correctly and honestly; there is simply no cab left by the time their
    # group is offered one.
    Neighbourhood(
        name="Chomu",
        home_address="Chomu, Jaipur",
        points=(("27.166000", "75.722000"),),
        residents=(_new(42, "Vivek Choudhary"),),
    ),
)

#: The student whose address was never geocoded. Excluded from grouping by name
#: rather than dropped from the totals — `NO_COORDINATES` in the run's report.
UNGEOCODED = _new(43, "Sneha Pandey")
UNGEOCODED_ADDRESS = "Sikar Road, Jaipur"


@dataclass(frozen=True)
class CabDriver:
    """One commute driver and the cab they run.

    `seat_capacity` is the only number that constrains a roster, and the six
    below are deliberately different: allocation offers each group the
    **smallest cab that fits**, which is only visible when the fleet is mixed.
    """

    phone: str
    full_name: str
    licence_number: str
    identity_number: str
    registration_number: str
    make: str
    model: str
    colour: str
    seat_capacity: int


#: Six verified cab drivers, one per pickup group the fixture produces — plus a
#: seventh group (Chomu) that deliberately has no cab left.
#:
#: Capacities 6/7/7/8/10/12 are chosen against the group sizes 9/8/7/7/7/6 so
#: that the allocation is worth watching: the nine-student group takes the
#: **ten**-seater rather than the idle twelve, and four cabs come out exactly
#: full.
CAB_DRIVERS: tuple[CabDriver, ...] = (
    CabDriver(
        phone="+919000030001",
        full_name="Vikram Singh",
        licence_number="RJ14-2026-3001",
        identity_number="AADHAAR-XXXX-3001",
        registration_number="RJ14-PA-3001",
        make="Maruti Suzuki",
        model="Eeco",
        colour="White",
        seat_capacity=6,
    ),
    CabDriver(
        phone="+919000030002",
        full_name="Sunita Meena",
        licence_number="RJ14-2026-3002",
        identity_number="AADHAAR-XXXX-3002",
        registration_number="RJ14-PA-3002",
        make="Maruti Suzuki",
        model="Ertiga",
        colour="Silver",
        seat_capacity=7,
    ),
    CabDriver(
        phone="+919000030003",
        full_name="Farhan Qureshi",
        licence_number="RJ14-2026-3003",
        identity_number="AADHAAR-XXXX-3003",
        registration_number="RJ14-PA-3003",
        make="Toyota",
        model="Innova Crysta",
        colour="Grey",
        seat_capacity=7,
    ),
    CabDriver(
        phone="+919000030004",
        full_name="Deepak Yadav",
        licence_number="RJ14-2026-3004",
        identity_number="AADHAAR-XXXX-3004",
        registration_number="RJ14-PA-3004",
        make="Mahindra",
        model="Marazzo",
        colour="Blue",
        seat_capacity=8,
    ),
    CabDriver(
        phone="+919000030005",
        full_name="Anita Sharma",
        licence_number="RJ14-2026-3005",
        identity_number="AADHAAR-XXXX-3005",
        registration_number="RJ14-PA-3005",
        make="Tata",
        model="Winger",
        colour="White",
        seat_capacity=10,
    ),
    CabDriver(
        phone="+919000030006",
        full_name="Manoj Gurjar",
        licence_number="RJ14-2026-3006",
        identity_number="AADHAAR-XXXX-3006",
        registration_number="RJ14-PA-3006",
        make="Force",
        model="Traveller",
        colour="White",
        seat_capacity=12,
    ),
)


# ------------------------------------------------------------------- ratings


@dataclass(frozen=True)
class Feedback:
    """One student's rating of one driver, on a ride created for the purpose."""

    rater_university_id: str
    score: int
    punctuality: int | None = None
    behaviour: int | None = None
    safety: int | None = None
    driving_quality: int | None = None
    comment: str = ""


#: Who is rated, and by whom. **Two cab drivers are deliberately absent**:
#: Anita Sharma and Manoj Gurjar are never rated, so the demonstration can show
#: an unrated driver beside a rated one — `average_rating: null` and every
#: category null, which is not the same as, and must not look like, zero.
#:
#: Category coverage is uneven on purpose. Deepak Yadav's raters never score
#: `safety` or `driving_quality`, so those stay null on a driver whose overall
#: average is not — the null-versus-zero distinction, visible on one screen.
RATINGS: dict[str, tuple[Feedback, ...]] = {
    "+919000030001": (  # Vikram Singh -> 5.00, 100 points
        Feedback("MUJ2427020036", 5, 5, 5, 5, 5, "Always on time, drives carefully."),
        Feedback("MUJ2427020037", 5, 5, 5, 5, 5),
    ),
    "+919000030002": (  # Sunita Meena -> 4.67, 93 points
        Feedback("MUJ2427020017", 5, 5, 5, 4, 5, "Very patient with the morning traffic."),
        Feedback("MUJ2427020018", 4, 4, 5, None, 4),
        Feedback("MUJ2427020019", 5, 5, 5, 5, 5, "Never had to wait."),
    ),
    "+919000030003": (  # Farhan Qureshi -> 4.50, 90 points
        Feedback("MUJ2427020023", 4, 4, 4, 5, 4),
        Feedback("MUJ2427020024", 5, 5, 5, 5, 5, "Clean cab, smooth drive."),
    ),
    "+919000030004": (  # Deepak Yadav -> 3.67, 73 points; safety/driving stay null
        Feedback("MUJ2427020001", 3, 3, 4, None, None, "Turned up about ten minutes late."),
        Feedback("MUJ2427020002", 4, 3, 4, None, None),
        Feedback("MUJ2427020003", 4, 4, 4, None, None),
    ),
}

#: David Kumar is rated on the three rides the ride demonstration already
#: creates, so no extra ride is invented for him: 5, 4, 4 -> 4.33, 87 points.
DAVID_FEEDBACK: tuple[Feedback, ...] = (
    Feedback("MUJ2427010101", 5, 5, 5, 5, 5, "Reached the gate before I did."),
    Feedback("MUJ2427010101", 4, 4, 4, 5, 4),
    Feedback("MUJ2427010101", 4, 5, 4, 4, 4, "Good trip, slightly long route."),
)


# ---------------------------------------------------------------- fee inputs

#: The college shutdown, placed in the month **two before** the reference month.
#: Twenty calendar days, comfortably over the fourteen-day threshold, so
#: `COLLEGE_HOLIDAY` fires for every billable student in that month. A holiday is
#: college-wide by definition, which is why it gets a month to itself rather
#: than competing with per-student absences.
HOLIDAY_NAME = "Semester break"
HOLIDAY_FIRST_DAY = 5
HOLIDAY_LAST_DAY = 24

#: Absences land in the month **before** the reference month, where no shutdown
#: is in the way, so Rule A and Rule B can be compared side by side.
#:
#: Sixteen consecutive calendar days always contain at least ten weekdays, and
#: five always contain at least three — so which weekday the month starts on
#: cannot change which rule fires. That is why these are spans rather than
#: counts of commute days.
EXTENDED_ABSENCE_FIRST_DAY = 6
EXTENDED_ABSENCE_SPAN_DAYS = 16
SHORT_ABSENCE_FIRST_DAY = 8
SHORT_ABSENCE_SPAN_DAYS = 5

#: Four students away long enough to halve the fee — Rule B, `EXTENDED_ABSENCE`.
#: Sarah Sharma is one of them, so the account the demo signs in as has a
#: reduced statement to open and a full one the month after.
EXTENDED_ABSENCE_STUDENTS = (
    "MUJ2427010101",  # Sarah Sharma
    "MUJ2427020001",  # Aditya Rathore
    "MUJ2427020017",  # Rahul Bansal
    "MUJ2427020036",  # Sameer Ansari
)

#: Eight students away briefly. Rule A **fires** for each of them and reduces
#: nothing, which is the point: the statement says so in words rather than
#: leaving a reader to infer it from silence.
SHORT_ABSENCE_STUDENTS = (
    "MUJ2427010808",  # Priya Nair
    "MUJ2427010909",  # Arjun Mehta
    "MUJ2427020002",  # Neha Chaudhary
    "MUJ2427020003",  # Rohan Saini
    "MUJ2427020010",  # Riya Malhotra
    "MUJ2427020023",  # Kabir Ahuja
    "MUJ2427020030",  # Simran Kaur
    "MUJ2427020037",  # Lavanya Rao
)

ABSENCE_REASON_EXTENDED = "Away from Jaipur — family commitment"
ABSENCE_REASON_SHORT = "Short personal leave"


def shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    """The month `delta` months from (`year`, `month`). Pure arithmetic."""
    index = year * 12 + (month - 1) + delta
    return index // 12, index % 12 + 1


def fee_months(year: int, month: int) -> tuple[tuple[int, int], ...]:
    """The three months the demonstration bills, oldest first.

    Two months back carries the college shutdown, one month back carries the
    absences, and the reference month itself is clean — so `/student/fees/`
    shows a history worth reading and `/student/fees/current/` is never empty.
    """
    return (
        shift_month(year, month, -2),
        shift_month(year, month, -1),
        (year, month),
    )


def holiday_range(year: int, month: int) -> tuple[date, date]:
    """The shutdown's span within its month."""
    return date(year, month, HOLIDAY_FIRST_DAY), date(year, month, HOLIDAY_LAST_DAY)


def absence_range(year: int, month: int, *, first_day: int, span: int) -> tuple[date, date]:
    """An absence's span, clipped so it can never run past the month's end."""
    from commute import calendar as fee_calendar

    _, last = fee_calendar.month_bounds(year, month)
    start = date(year, month, first_day)
    return start, min(start + timedelta(days=span - 1), last)


# -------------------------------------------------------------------- phones


def student_phones() -> tuple[str, ...]:
    """Every student phone this dataset introduces, existing accounts aside."""
    return tuple(
        resident.phone
        for area in NEIGHBOURHOODS
        for resident in area.residents
        if not resident.existing
    ) + (UNGEOCODED.phone,)


def driver_phones() -> tuple[str, ...]:
    return tuple(driver.phone for driver in CAB_DRIVERS)


def demo_phones() -> tuple[str, ...]:
    """Every account this dataset owns.

    `seed_demo --reset` deletes any user that is not a documented demo account,
    so a roster missing from here would be wiped the moment it was seeded.
    """
    return student_phones() + driver_phones()


# ---------------------------------------------------------------- seeding

#: The campus every commute ends at. The same coordinates `seed_demo` and the
#: mobile app already use for MUJ's main gate.
CAMPUS = ("MUJ - Main Gate", "26.843100", "75.565100")

COLLEGE_NAME = "Manipal University Jaipur"


def seed_students(*, password: str, upsert_user) -> tuple[int, int]:
    """Place the roster on the map. Returns (created, placed).

    Existing accounts are **placed, never re-created**: Sarah, Priya and Arjun
    keep their phone, university id, guardian, rides, payments and complaints,
    and gain only coordinates. Everything the rest of the demonstration depends
    on is therefore untouched by this module.

    Coordinates are written even where a row already exists, because a demo
    reset must converge on the documented dataset rather than on whatever a
    previous experiment left behind.
    """
    from accounts.models import StudentProfile
    from core import domain

    created = placed = 0

    for area in NEIGHBOURHOODS:
        for index, resident in enumerate(area.residents):
            latitude, longitude = area.coordinates(index)
            profile, made = _upsert_student(
                resident,
                password=password,
                upsert_user=upsert_user,
                home_address=area.home_address,
                latitude=latitude,
                longitude=longitude,
                domain=domain,
                model=StudentProfile,
            )
            created += int(made)
            placed += 1

    _upsert_student(
        UNGEOCODED,
        password=password,
        upsert_user=upsert_user,
        home_address=UNGEOCODED_ADDRESS,
        latitude=None,
        longitude=None,
        domain=domain,
        model=StudentProfile,
    )
    return created, placed


def _upsert_student(
    resident: Resident,
    *,
    password: str,
    upsert_user,
    home_address: str,
    latitude,
    longitude,
    domain,
    model,
):
    """One student row, converged on the fixture."""
    user, _ = upsert_user(
        resident.phone,
        full_name=resident.full_name,
        role=domain.ROLE_STUDENT,
        password=password,
    )
    profile, made = model.objects.get_or_create(
        user=user,
        defaults={
            "university_id": resident.university_id,
            "college_name": COLLEGE_NAME,
            "home_address": home_address,
            "verification_state": domain.VERIFICATION_VERIFIED,
        },
    )
    # An existing student keeps their address — Sarah's says "Vaishali Nagar,
    # Jaipur" and that is where the fixture puts her — but the coordinates and
    # the college are written every time, because grouping and the fee engine
    # both read them and a stale value there is a wrong roster or a wrong bill.
    profile.home_latitude = latitude
    profile.home_longitude = longitude
    profile.college_name = COLLEGE_NAME
    if not profile.home_address:
        profile.home_address = home_address
    profile.save(
        update_fields=[
            "home_latitude",
            "home_longitude",
            "college_name",
            "home_address",
            "updated_at",
        ]
    )
    return profile, made


def seed_fleet(*, password: str, upsert_user, admin_user) -> list:
    """Six verified cab drivers, each through the real verification workflow.

    Documents are submitted and an admin approves them, which is what verifies
    the cab's RC as well — so every vehicle here reached VERIFIED the way the
    API would have taken it, not by having the column written.

    `is_cab` is set directly, and it is the one field that has to be: no service
    writes it, because nothing in the API registers a vehicle into the shared
    commute fleet. That is fixture configuration, not a bypassed rule.
    """
    from accounts import verification
    from accounts.models import DriverProfile
    from core import domain

    profiles = []
    for spec in CAB_DRIVERS:
        user, _ = upsert_user(
            spec.phone,
            full_name=spec.full_name,
            role=domain.ROLE_DRIVER,
            password=password,
        )
        profile, _ = DriverProfile.objects.get_or_create(
            user=user, defaults={"licence_number": spec.licence_number}
        )

        vehicle = verification.register_vehicle(
            driver=profile,
            registration_number=spec.registration_number,
            make=spec.make,
            model=spec.model,
            colour=spec.colour,
            seat_capacity=spec.seat_capacity,
        )
        # Capacity is the constraint a roster is built against, so converge it
        # even when the row already existed.
        if not vehicle.is_cab or vehicle.seat_capacity != spec.seat_capacity:
            vehicle.is_cab = True
            vehicle.seat_capacity = spec.seat_capacity
            vehicle.save(update_fields=["is_cab", "seat_capacity", "updated_at"])

        if profile.verification_state != domain.VERIFICATION_VERIFIED:
            if not profile.has_submitted_documents:
                verification.submit_documents(
                    driver=profile,
                    licence_number=spec.licence_number,
                    identity_number=spec.identity_number,
                )
                profile.refresh_from_db()
            verification.approve(public_id=profile.public_id, actor=admin_user)
            profile.refresh_from_db()

        # A commute driver is on duty. Grouping does not care — a roster is
        # durable and must not dissolve because a driver closed the app — but
        # accepting the rides that carry a rating does.
        if not profile.is_online:
            profile.is_online = True
            profile.save(update_fields=["is_online", "updated_at"])

        profiles.append(profile)
    return profiles


def seed_calendar(*, year: int, month: int) -> tuple[int, int]:
    """The college shutdown and the student absences. Returns (holidays, absences).

    Both are positioned **relative to the reference month**, never hardcoded, so
    the same fixture produces the same rules firing whenever it is run.
    """
    from accounts.models import StudentProfile
    from commute.models import CollegeHoliday, StudentAbsence

    holiday_year, holiday_month = shift_month(year, month, -2)
    start, end = holiday_range(holiday_year, holiday_month)
    _, holiday_made = CollegeHoliday.objects.get_or_create(
        name=HOLIDAY_NAME,
        start_date=start,
        defaults={"end_date": end, "college_name": "", "is_active": True},
    )

    absence_year, absence_month = shift_month(year, month, -1)
    extended = absence_range(
        absence_year,
        absence_month,
        first_day=EXTENDED_ABSENCE_FIRST_DAY,
        span=EXTENDED_ABSENCE_SPAN_DAYS,
    )
    short = absence_range(
        absence_year,
        absence_month,
        first_day=SHORT_ABSENCE_FIRST_DAY,
        span=SHORT_ABSENCE_SPAN_DAYS,
    )

    absences = 0
    for university_ids, span, reason in (
        (EXTENDED_ABSENCE_STUDENTS, extended, ABSENCE_REASON_EXTENDED),
        (SHORT_ABSENCE_STUDENTS, short, ABSENCE_REASON_SHORT),
    ):
        for university_id in university_ids:
            student = StudentProfile.objects.filter(university_id=university_id).first()
            if student is None:
                continue
            _, made = StudentAbsence.objects.get_or_create(
                student=student,
                start_date=span[0],
                end_date=span[1],
                defaults={"reason": reason},
            )
            absences += int(made)

    return int(holiday_made), absences


def build_roster(*, actor=None):
    """Group every placed student into a cab, then check the result.

    Nothing here decides anything. `assignment.recompute` runs the real
    algorithm and writes the real rows; `assignment.verify` then re-reads them
    and re-derives every invariant from the students' own coordinates. A fixture
    that broke the 6 km rule or overfilled a cab would fail here rather than
    reach a demonstration.
    """
    from commute import assignment

    result = assignment.recompute(actor=actor)
    problems = assignment.verify()
    if problems:
        raise RuntimeError(
            "The seeded commute roster violates its own invariants: " + "; ".join(problems)
        )
    return result


def seed_ratings(*, cab_drivers, david) -> int:
    """Post-ride ratings, every one through `ratings.submit_rating`.

    A rating needs a completed ride, so one is created per rating for the cab
    drivers — booked, accepted, driven and completed through `rides.services`,
    exactly as the ride demonstration's own rides are. David Kumar is rated on
    the three rides that already exist, so nothing extra is invented for him.

    Returns the number of ratings written.
    """
    from accounts.models import StudentProfile
    from engagement import ratings as rating_service
    from rides.models import Ride

    written = 0
    by_phone = {profile.user.phone: profile for profile in cab_drivers}

    for phone, feedback in RATINGS.items():
        driver = by_phone.get(phone)
        if driver is None:
            continue
        for entry in feedback:
            student = (
                StudentProfile.objects.filter(university_id=entry.rater_university_id)
                .select_related("user")
                .first()
            )
            if student is None:
                continue
            ride = _completed_commute_ride(student=student, driver=driver)
            written += int(_rate(rating_service, student, ride, entry))

    completed = list(
        Ride.objects.filter(driver=david, state="COMPLETED").order_by("pk")[: len(DAVID_FEEDBACK)]
    )
    for ride, entry in zip(completed, DAVID_FEEDBACK, strict=False):
        student = ride.student
        written += int(_rate(rating_service, student, ride, entry))

    return written


def _rate(rating_service, student, ride, entry: Feedback) -> bool:
    """Submit one rating, unless this rider has already rated this ride."""
    if rating_service.rating_by(ride=ride, rater=student.user) is not None:
        return False
    rating_service.submit_rating(
        student=student,
        rater=student.user,
        public_id=ride.public_id,
        score=entry.score,
        comment=entry.comment,
        punctuality=entry.punctuality,
        behaviour=entry.behaviour,
        safety=entry.safety,
        driving_quality=entry.driving_quality,
    )
    return True


def _completed_commute_ride(*, student, driver):
    """One student's completed run to campus, through the real state machine.

    Home to campus, using the student's own coordinates — so the fare and the
    distance are the real ones for where they actually live.
    """
    from core import domain
    from rides import fares, services

    trip = {
        "pickup_address": student.home_address or "Jaipur",
        "pickup_latitude": student.home_latitude,
        "pickup_longitude": student.home_longitude,
        "dropoff_address": CAMPUS[0],
        "dropoff_latitude": CAMPUS[1],
        "dropoff_longitude": CAMPUS[2],
    }
    _, fare = fares.quote_for_trip(
        trip["pickup_latitude"],
        trip["pickup_longitude"],
        trip["dropoff_latitude"],
        trip["dropoff_longitude"],
    )
    ride = services.create_ride(
        student=student, ride_type=domain.RIDE_TYPE_NOW, fare_amount=fare, **trip
    )
    services.accept_ride(ride_id=ride.pk, driver=driver)
    services.mark_arriving(ride_id=ride.pk, driver=driver)
    services.mark_arrived(ride_id=ride.pk, driver=driver)
    services.start_trip(ride_id=ride.pk, driver=driver)
    return services.complete_trip(ride_id=ride.pk, driver=driver)


def seed_fees(*, year: int, month: int) -> list:
    """One statement per billable student for three months.

    `billing.recompute_month` does every calculation and every write. No amount,
    rate or reason is chosen here — which is what makes the demonstration's
    numbers the engine's own rather than a fixture's opinion of them.
    """
    from commute import billing

    return [
        billing.recompute_month(year=period_year, month=period_month)
        for period_year, period_month in fee_months(year, month)
    ]
