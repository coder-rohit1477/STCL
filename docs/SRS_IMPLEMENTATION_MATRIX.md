# SRS implementation matrix

Every requirement in [`STCL-PBL-Report.pdf`](STCL-PBL-Report.pdf) §3.1.2
(functional), §3.1.3 (non-functional) and §3.1.4 (use cases), mapped to what
actually exists.

**Requirements are quoted as written.** Where the implementation does less than
the SRS asks, that is recorded as PARTIAL or NOT IMPLEMENTED — the requirement is
never reworded to match what was built.

| Status | Means |
|---|---|
| **IMPLEMENTED** | works end to end, enforced server-side, covered by tests |
| **PARTIAL** | some of the requirement works; what is missing is stated |
| **SIMULATED** | the flow is real but a third party is stubbed or a feed is synthetic; labelled as such in the UI |
| **NOT IMPLEMENTED** | not built |

Summary across the 48 functional rows below (each row's leading status):
**25 IMPLEMENTED · 12 PARTIAL · 5 SIMULATED · 6 NOT IMPLEMENTED**.

---

## User Module (Student/Driver) — §3.1.2

| SRS requirement | Backend | Entity | API | UI | Demo | Status |
|---|---|---|---|---|---|---|
| **Registration** — "create an account by providing necessary details (name, contact, email, password)" | `accounts.serializers.RegistrationSerializer` | `User`, `StudentProfile`, `DriverProfile` | `POST /auth/register/` | Flutter sign-in screen (sign-up via API) | `verify_phase5` §2 | **IMPLEMENTED** — ADMIN deliberately not self-registerable |
| **Login** — "log in securely using their credentials" | `simplejwt`; phone is `USERNAME_FIELD` | `User` | `POST /auth/token/`, `/auth/token/refresh/`, `/auth/logout/`, `/auth/logout/all/`, `GET /auth/me/` | Flutter sign-in; admin panel sign-in | `verify_phase6` §1, browser §3 | **IMPLEMENTED** — single-use refresh tokens with reuse detection, server-side sign-out, OS keychain on phones |
| **Profile Management** — "view **and edit** their profile information, including contact details and vehicle information (for drivers)" | read: `MeView`, `DriverProfileView`; vehicle: `verification.register_vehicle` | `User`, `DriverProfile`, `Vehicle` | `GET /auth/me/`, `GET /driver/profile/`, `GET/POST /driver/vehicle/` | Driver documents screen | `verify_phase6` §4 | **PARTIAL** — a driver can register/edit their **vehicle** and document numbers, but there is **no endpoint to edit name, email or phone**. Nothing in either app edits a user record. |
| **Verification (driver)** — "must undergo a verification process (document upload, admin approval) to become active" | `accounts.verification` | `DriverProfile.verification_state`, `documents_submitted_at` | `POST /driver/documents/`, `POST /admin/drivers/<id>/approve/` `/reject/` | Driver documents screen; admin **Driver Verification** | `verify_phase5` §2–4, browser §5 | **IMPLEMENTED** — but **document *files* are not uploaded by any client**; see the row below |
| Document **upload** — "document upload" | `FileField` + `MultiPartParser` accepted | `DriverProfile.licence_document`, `.identity_document`, `Vehicle.registration_document` | `POST /driver/documents/` accepts `multipart/form-data` | Driver screen submits **reference numbers only** | panel shows `has_file: false` honestly | **PARTIAL** — the API accepts and stores real files; no client attaches one (no file-picker plugin). Both UIs say "no scan attached" rather than implying otherwise. |
| **Verification (student)** — "Students may also require verification (e.g., university email)" | field only | `StudentProfile.verification_state`, `university_id` | shown in `GET /admin/students/` | admin **Students** column | — | **PARTIAL** — the state exists and is displayed; **nothing moves it** except `seed_demo`. No university-email flow. |

## Booking Module — §3.1.2

| SRS requirement | Backend | Entity | API | UI | Demo | Status |
|---|---|---|---|---|---|---|
| **Book Now** — "request immediate rides" | `rides.services.create_ride` | `Ride` (`ride_type=NOW`) | `POST /rides/` | Student **Book now** | `verify_phase6` §3 | **IMPLEMENTED** |
| **Schedule Ride** — "book rides in advance for specific dates and times" | `services.validate_schedule` | `Ride.scheduled_for` (`ride_type=SCHEDULED`) | `POST /rides/` | Student booking screen | `test_booking_flow` | **IMPLEMENTED** for a single future ride |
| **Recurring booking** — §3.1.4: "recurring booking (e.g., daily for a week/month)" | monthly **plan** covering a route | `Subscription` (route, `weekdays`, `pickup_time`) | `POST /subscriptions/` | Student **Monthly commute** | `verify_phase6` §9 | **PARTIAL** — a plan stores the schedule and **pays for** the commute, but **no `Ride` rows are generated automatically** for each day. The student still books each ride. |
| **Cancel Ride** — "both students and drivers can cancel a ride under specific conditions, with potential penalties or notifications" | `services.cancel_ride` | `Ride.cancelled_by`, `.cancellation_reason` | `POST /rides/<id>/cancel/` | Student and driver ride screens | `verify_phase6` §8 | **PARTIAL** — role-specific conditions and notifications are enforced (`IN_PROGRESS` cannot be cancelled; the other party is notified). **No penalties** are calculated or charged. |

## Payment Module — §3.1.2

| SRS requirement | Backend | Entity | API | UI | Demo | Status |
|---|---|---|---|---|---|---|
| **View Fare** — "see the estimated or fixed fare for a ride before booking" | `rides.fares` | — (computed) | `POST /rides/quote/` | Student booking screen | `verify_phase6` §3 | **IMPLEMENTED** — fixed formula, with a breakdown |
| **Make Payment** — "payments for rides using integrated digital payment methods" | `payments.services.verify_payment`, HMAC-SHA256 | `Payment` | `POST /rides/<id>/pay/`, `/payments/<id>/verify/` | Student payment screen | `verify_phase6` §8b | **SIMULATED** — the signature check is real; the **gateway is a sandbox**. The Razorpay HTTP client exists and has **never contacted Razorpay** (no key was available). No real money moves. |
| Payment methods — "UPI, debit/credit cards, or wallets" | `PAYMENT_METHOD_CHOICES` | `Payment.method` | `method` on verify | shown on receipts | `test_payments` | **PARTIAL** — UPI / CARD / WALLET are recorded as the method of a sandbox payment. No method-specific gateway flow exists, because no gateway was reachable. |
| **View History** — "past ride history and payment records" | ride + payment querysets | `Ride`, `Payment` | `GET /rides/`, `GET /payments/`, `GET /payments/<id>/` | Student ride history, payment history | `verify_phase6` §8b | **IMPLEMENTED** |
| **Monthly Subscription** — "opt for and manage monthly payment plans for regular commutes" | `payments.services.create_subscription`, `activate_subscription` | `Subscription` | `POST /subscriptions/quote/` `/subscriptions/`, `GET /subscriptions/active/`, `DELETE /subscriptions/<id>/` | Student **Monthly commute** | `verify_phase6` §9 | **IMPLEMENTED** for one month — activated only by a verified payment. **No recurring billing, mandate or auto-renewal.** |
| **Pay the monthly commute fee** (commute arc) | `commute.billing.open_fee_payment`, `verify_fee_payment` | `MonthlyFeeStatement`, `FeePayment` | `POST /student/fees/<id>/pay/`, `/student/fee-payments/<id>/verify/` `/fail/` `/demo-complete/`; `GET /admin/fee-payments/` | Student **Monthly fees** Pay flow; admin **Payments → Monthly fees** | `test_fee_payment_api`, browser e2e | **SIMULATED** — end to end through the sandbox, verified in a real browser. The Razorpay checkout is wired and its server half is tested with genuine Razorpay-format signatures, but it has **never contacted Razorpay**. No webhook reconciliation. |
| Receipts — "view payment history and receipts" | `Payment.reference` | `Payment` | `GET /payments/<id>/` | Student receipt view | `verify_phase6` §8b | **IMPLEMENTED** |

## Tracking Module — §3.1.2

| SRS requirement | Backend | Entity | API | UI | Demo | Status |
|---|---|---|---|---|---|---|
| **Real-time Tracking** — "students and authorized guardians can track the driver's location in real-time on a map" | `rides.tracking`, `rides.maps` | `RideLocationPing` | `GET /rides/<id>/track/` | Student, driver, guardian maps; admin ride detail | `verify_phase6` §5–6, browser §12 | **SIMULATED** — the feed, the map and the ETA are real and shared by all four screens, but positions are **server-computed**, not from a device GPS. Every client labels the feed simulated. Delivery is **pushed** over a WebSocket (`/rides/<id>/track/live/`, same access rule and payload as `/track/`) to student and guardian; polling remains as the fallback. |
| Map rendering | `maps.static_map_url` / `maps.canvas_plan` | — | `map` block on `/track/` | `RideMapView` (Flutter), `RideMapView.tsx` (panel) | browser §12 | **SIMULATED** — with `GOOGLE_MAPS_API_KEY` the backend builds real Google Static Maps URLs; **no key was available, so only the labelled "Preview map" fallback has ever rendered.** |
| ETA — "estimated time of arrival (ETA) for both pick-up and drop-off" | `maps.eta_minutes` | — | `eta_minutes`, `eta_basis` | tracking cards, admin ride detail | `verify_phase6` §5 | **PARTIAL** — an ETA is given for the current leg from a fixed 22 km/h assumption, and `eta_basis: ESTIMATE_FIXED_SPEED` says so. **Not traffic-aware**; no Directions API call exists. |
| **SOS Button** — "a prominent SOS button in the student app to alert emergency contacts or authorities" | `safety.services.raise_sos` | `SOSEvent`, `SOSAlert`, `EmergencyContact` | `POST /sos/trigger/` | `SosButton` on the live ride screen | `verify_phase6` §7 | **IMPLEMENTED** as a record and fan-out — alerts to contacts, guardians and every admin, each an auditable row. **Nothing is delivered**: every row is `delivered=false` with a reason. No SMS, call or push. No "authorities" integration. |
| **Geofencing** — "defining geographical boundaries for pick-up and drop-off points to ensure rides stay within designated areas" | model only | `Geofence` (centre, radius, `is_active`) | — | — | — | **NOT IMPLEMENTED** — the entity exists and is seeded, but **no booking is checked against it**. `rides.services` and `rides.serializers` never reference `Geofence`. |

## Admin Module — §3.1.2

| SRS requirement | Backend | Entity | API | UI | Demo | Status |
|---|---|---|---|---|---|---|
| **Dashboard** — "an overview of system activity, including active users, ongoing rides, and revenue" | `console.services.dashboard` | aggregates over all | `GET /admin/dashboard/` | admin **Dashboard** | browser §4, `verify_phase6` §2 | **IMPLEMENTED** — live aggregates; no hardcoded figure anywhere |
| **Manage Drivers** — "approve/reject driver applications, view driver profiles, and manage their status" | `accounts.verification` | `DriverProfile` | `GET /admin/drivers/`, `/admin/drivers/<id>/`, `POST …/approve/` `…/reject/` | **Driver Verification**, **Drivers** | browser §5, §7 | **PARTIAL** — approve, reject with a reason, resubmission, and full profile viewing all work. "Manage their status" beyond verification (suspend, deactivate, force offline) is **not built** — `VERIFIED` is terminal and no endpoint reaches suspension. |
| **Manage Students** — "view student profiles and manage their accounts" | `console.services.students` | `StudentProfile` | `GET /admin/students/` | admin **Students** | browser §6 | **PARTIAL** — viewing, searching and filtering work. **No account management**: no edit, no deactivate, no verification action. |
| **View Trips** — "monitor all ongoing and completed trips" | `console.services.rides`, `ride_detail` | `Ride` | `GET /admin/rides/`, `/admin/rides/<id>/` | admin **Rides** + ride detail | browser §8, §12 | **IMPLEMENTED** — all five states, both parties, vehicle, fare, map, ETA. Read-only: `POST` returns 405. |
| **Handle Complaints** — "a system for users to report issues, which admins can review and resolve" | `engagement.complaints` | `Complaint` | `POST /complaints/`, `GET /admin/complaints/`, `POST /admin/complaints/<id>/state/` | Student **Report a problem**; admin **Complaints** | browser §10, `verify_phase5` §8 | **IMPLEMENTED** — OPEN → IN_REVIEW → RESOLVED/DISMISSED, with a mandatory response the reporter reads |
| Admin login — §3.1.4: "Admin logs into the STCL Admin Web Panel" | `console.views.AdminLoginView` | `User` (role ADMIN) | `POST /admin/login/` | admin sign-in screen | browser §1–3 | **IMPLEMENTED** — role gate at token-issue time; a non-admin receives no token |

## Notification Module — §3.1.2

| SRS requirement | Backend | Entity | API | UI | Demo | Status |
|---|---|---|---|---|---|---|
| Ride notifications — "ride requests, confirmations, cancellations, and updates" | `engagement.services.notify*` | `Notification` | `GET /notifications/`, `/unread-count/`, `POST …/read/` | Notification bell + inbox (all roles) | `verify_phase6` §7 | **IMPLEMENTED** as persisted, addressed records |
| SOS fan-out — "alerts triggered by the SOS feature are **instantly sent** to registered contacts and administrators" | `safety.services._fan_out` | `SOSAlert` | included in `/sos/trigger/` response | admin SOS queue; guardian inbox | `verify_phase6` §7 | **PARTIAL** — recipients are resolved and recorded instantly and correctly. **Nothing is sent**: `delivered=false`, with the reason on every row. |
| **Real-time push** — "real-time push notifications" | `pending_push_tokens` seam only | `DeviceToken`, `Notification.pushed_at` | `POST /notifications/devices/` | — | `pushed_at` always null | **NOT IMPLEMENTED** — tokens are stored for a future FCM phase; **nothing is ever pushed** and `pushed_at` is null on all ~50 seeded rows. Clients poll. |
| Reminders — "reminders for scheduled rides and pending payments" | — | — | — | — | — | **NOT IMPLEMENTED** — no scheduler exists (no Celery, no cron) |

## Location and Navigation Module — §3.1.2

| SRS requirement | Backend | Entity | API | UI | Demo | Status |
|---|---|---|---|---|---|---|
| Live location sharing | `rides.tracking` | `RideLocationPing` | `GET /rides/<id>/track/` | four screens, one feed | `verify_phase6` §5 | **SIMULATED** — see Real-time Tracking above |
| **Route optimization** — "suggesting the most efficient routes using map-based services" | — | — | — | — | — | **NOT IMPLEMENTED** — geometry is a straight line between endpoints. No Directions API, no routing, no navigation. |
| ETA display | `maps.eta_minutes` | — | `eta_minutes` | tracking cards | `verify_phase6` §5 | **PARTIAL** — fixed-speed estimate, disclosed as such |

## Security and Verification Module — §3.1.2

| SRS requirement | Backend | Entity | API | UI | Demo | Status |
|---|---|---|---|---|---|---|
| **OTP-based authentication** — "users are required to verify their accounts through OTP-based authentication during registration and login" | field only | `User.is_phone_verified` | — | — | — | **NOT IMPLEMENTED** — the flag exists (and its help text names OTP) but **there is no OTP generation, delivery or challenge anywhere in the codebase**. Login is phone + password only. |
| Driver document review — "documents … reviewed by the administrator, and only approved drivers are allowed to access the platform" | `accounts.verification`, `IsVerifiedDriver` | `DriverProfile`, `Vehicle` | `POST /admin/drivers/<id>/approve/` | admin **Driver Verification** | `verify_phase5` §2–4 | **IMPLEMENTED** — enforced by `can_accept_rides` on every ride endpoint, not by hiding a button |
| **Secure Authentication** — §3.1.3: "JWT … to protect user sessions" | `simplejwt` | — | all endpoints | both clients | browser §1–3, §18 | **IMPLEMENTED** — plus refresh-on-401 in the panel and a role gate on admin sign-in |
| **Input Validation** — §3.1.3: "rigorous validation of all user inputs" | DRF serializers everywhere; no raw SQL | DB `CheckConstraint`s | every endpoint | client-side forms too | `test_permissions`, browser §16 | **IMPLEMENTED** — the ORM parameterises all queries; amounts and states are not accepted as input at all |
| **Data Encryption** — §3.1.3: "sensitive user data (passwords, payment info) must be encrypted at rest and in transit" | Django PBKDF2 password hashing; **no card data stored at all** | `User.password` | — | — | schema grep: 0 columns matching card/cvv/pan/secret | **PARTIAL** — passwords are hashed, and payment card data is never stored (only an order id, payment id and signature). **No TLS** in local development, and **no database-level encryption at rest**. |

## Feedback and Rating Module — §3.1.2

| SRS requirement | Backend | Entity | API | UI | Demo | Status |
|---|---|---|---|---|---|---|
| **Rating System** — "students can rate drivers based on their experience", "vice-versa" (§1.2) | `engagement.ratings` | `Rating` (score 1–5 plus four aspects, unique per rater per ride, cannot rate self) | `POST /rides/<id>/rating/`; `POST /driver/rides/<id>/rating/`; `GET /driver/rides/history/`; `GET /driver/performance/`; `my_rating_score` on `GET /rides/` | Student **Rate your driver** from a completed ride, with a **Rate** hint in history; driver **Rate your passenger** on finishing a trip or later from **Trip history**, and **My ratings** (Flutter); admin **Students** "Rated by drivers" | `test_ratings` (41), `test_student_ratings` (23), `test_driver_portal_api`, `ratings_test`, `driver_commute_test`, browser e2e (both directions) | **IMPLEMENTED** — both ways, once per rater per ride, on completed rides only, with the subject always resolved from the ride. A student rates the driver (four optional aspects, stored as null when skipped) and the driver's standing is recomputed from the rows; the driver sees it without the student's name. A driver rates the student on punctuality and behaviour only (safety and driving are not a passenger's to answer for); the student never reads it, and the transport office sees each student's average. A driver who skips rating when the trip ends can rate later from **Trip history**, which marks each finished trip **Rate** or with the score given. |
| Complaints — "submit feedback or complaints regarding any issues faced" | `engagement.complaints` | `Complaint` | `POST /complaints/` | Student **Report a problem** | browser §10 | **IMPLEMENTED** |
| Admin review — "administrators can monitor these reviews and take appropriate actions" | `engagement.complaints.set_state` | `Complaint` | `POST /admin/complaints/<id>/state/` | admin **Complaints** | `verify_phase5` §8 | **IMPLEMENTED** for complaints. Ratings are visible to admins as averages (driver standing, the student "Rated by drivers" column), but there is no moderation action on an individual rating. |

## Ride Management Module — §3.1.2

| SRS requirement | Backend | Entity | API | UI | Demo | Status |
|---|---|---|---|---|---|---|
| Status tracking — "requested, accepted, ongoing, completed, or cancelled" | `Ride.transition_to` | `Ride.state` | every ride endpoint | all four roles | `verify_phase6` §8 | **IMPLEMENTED** — six states, illegal moves return 409 and write nothing |
| Ride history | ride querysets | `Ride` | `GET /rides/` | student history; admin register | browser §8 | **IMPLEMENTED** |
| **Automatic matching** — "automatic matching of students with the nearest available drivers" | — | — | `GET /driver/requests/` | driver queue | `verify_phase6` §4 | **NOT IMPLEMENTED** — drivers **pull** from a shared queue ordered by pickup time. There is no dispatch, no assignment, and **no distance calculation between driver and student** — `available_rides_for` does not sort by proximity and driver location is not tracked outside a ride. |

## Payment and Transaction Module — §3.1.2

| SRS requirement | Backend | Entity | API | UI | Demo | Status |
|---|---|---|---|---|---|---|
| Transaction record — "maintains a record of all transactions" | `payments` app | `Payment` | `GET /payments/`, `GET /admin/payments/` | student history; admin ledger | browser §11 | **IMPLEMENTED** — including FAILED attempts, which survive their own rejection |
| Fixed, transparent pricing (§1.2 excludes "Advanced AI-based Dynamic Pricing") | `rides.fares` | `Ride.fare_amount` | `POST /rides/quote/` | fare shown before booking | `test_fares` | **IMPLEMENTED** — and the exclusion is honoured: there is no surge, demand or time component anywhere in the calculation |

## Non-functional requirements — §3.1.3

| SRS requirement | Status | Evidence / gap |
|---|---|---|
| **Secure Authentication (JWT)** | **IMPLEMENTED** | `simplejwt`; role permissions on every endpoint |
| **Input Validation** | **IMPLEMENTED** | DRF serializers, DB constraints, ORM parameterisation |
| **Data Encryption** | **PARTIAL** | passwords hashed; no card data stored; **no TLS locally, no encryption at rest** |
| **Error Handling** — "gracefully manage unexpected situations and inform users appropriately" | **IMPLEMENTED** | 409 on illegal transitions; `ApiException.userMessage` (Flutter) and `ApiError.userMessage` (panel) turn every failure into a sentence, never a stack trace. Verified in-browser: unreachable API, 500, and expired session all handled; a failed poll keeps the last good data behind a "Showing the last successful read" banner. |
| **API Response Time** — "under 500 ms under normal load" | **NOT MEASURED** | no load testing was done. Indexes exist on every hot query path (`ride_state_created_idx`, `ride_driver_state_idx`, `sos_state_created_idx`, `complaint_state_created_idx`, …) but no timing evidence is claimed. |
| **App Load Time** — "within 3 seconds" | **NOT MEASURED** | the Flutter app has run only as a web build, locally; no phone load time was measured (no Android SDK / Xcode) |
| **Real-time Tracking latency** — "within 5–10 seconds" | **PARTIAL** | each location is pushed as soon as it is stored: measured **≤ 0.3 s** to both student and guardian in the browser e2e. When the socket is down the app polls every 4–5 s, still within range. Partial only because the feed is simulated, not a real device; the admin panel still polls every 10 s |
| **Intuitive UI/UX**, **Minimal Clicks** | **IMPLEMENTED** | verified in a real browser for the panel: 8 screens, light and dark, 1440 px and 390 px, no blank screens, no overflow, no console errors |
| **Accessibility** | **PARTIAL** | semantic HTML, labelled form controls, `aria-current` on navigation, focus-visible outlines, `role="alert"`/`role="status"`; **no screen-reader testing and no contrast audit were performed** |
| **Uptime 99.9%** | **NOT IMPLEMENTED** | a local development server; no deployment, no monitoring |
| **Data Backups** | **NOT IMPLEMENTED** | none configured |
| **Concurrent Users (1000)** | **NOT IMPLEMENTED** | never tested. Row-level locking (`SELECT … FOR UPDATE`) makes ride acceptance correct under concurrency, and a test proves two drivers racing serialise — but that is correctness, not scale. |
| **Database Performance** — "efficient database indexing and query optimization" | **IMPLEMENTED** | purpose-built indexes per access pattern; `select_related`/`prefetch_related` on every list endpoint |
| **Cloud Infrastructure** | **NOT IMPLEMENTED** | runs locally only; no AWS/GCP deployment |

## Use case scenarios — §3.1.4 and §1.3

| Scenario | Status | Notes |
|---|---|---|
| **§1.3 Scenario 1 / §3.1.4 "Student books a scheduled ride"** — schedule a daily commute for the month, consolidated monthly payment | **PARTIAL** | The **monthly plan** exists: route, weekday schedule, pickup time, a server-priced monthly fare, one consolidated sandbox payment, and coverage of matching rides. **The recurring rides are not generated** — the student books each one, and the plan settles it. "Available vehicle types" from the use-case flow does not exist. |
| **§1.3 Scenario 2 — "Parent uses the app to track their child's ride in real-time"** | **IMPLEMENTED** (tracking itself SIMULATED) | Guardian sees the ride status, driver details, vehicle information and the live position on a map, and receives notification records when the ride starts and ends. Access is granted by the student and revocable — revoking live location removes the map. Read-only by construction: no guardian token reaches any mutating endpoint. |
| **§1.3 Scenario 3 / §3.1.4 "Driver verification process"** — register, submit documents, admin approves, driver goes online and accepts a ride | **IMPLEMENTED** | The full chain is asserted end to end by `verify_phase5.py` (§2–5) and shown in the browser. The driver is *notified* of the decision as a record; **the notification is not pushed**. |

---

## What the SRS excludes, and is correctly absent

§1.2 lists these as out of scope. None is present:

- **Hardware / in-cab IoT integration** — absent
- **Public transport system integration** — absent
- **Advanced AI-based dynamic pricing** — absent. Pricing is
  `max(base + distance × rate, minimum)` with no demand or time input, and
  `pricing_model: "FIXED"` is returned on every quote.

## Gaps worth naming to a mentor

The NOT IMPLEMENTED functional requirements, in the order they would matter:

1. **OTP authentication** (§3.1.2 Security and Verification) — the field exists, the flow does not.
2. **Automatic nearest-driver matching** (§3.1.2 Ride Management) — drivers pull from a queue; no proximity logic exists.
3. **Push notifications** (§3.1.2 Notification) — every record is written and marked undelivered.
4. **Geofencing enforcement** (§3.1.2 Tracking) — entity seeded, never checked against a booking.
5. **Reminders** (§3.1.2 Notification) — no scheduler exists to send them.

Plus **route optimization** (§3.1.2 Location and Navigation), which needs the
Directions API the project has no key for.
