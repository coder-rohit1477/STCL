import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import 'core/api/api_client.dart';
import 'core/domain/generated.dart';
import 'features/auth/session.dart';
import 'features/complaints/complaints_controller.dart';
import 'features/complaints/complaints_repository.dart';
import 'features/driver/commute/commute_controller.dart';
import 'features/driver/commute/commute_repository.dart';
import 'features/driver/driver_home.dart';
import 'features/guardian/guardian_home.dart';
import 'features/guardian/guardian_controller.dart';
import 'features/guardian/guardian_repository.dart';
import 'features/notifications/notifications_controller.dart';
import 'features/notifications/notifications_repository.dart';
import 'features/notifications/notifications_screen.dart';
import 'features/payments/payments_controller.dart';
import 'features/payments/payments_repository.dart';
import 'features/ratings/ratings_controller.dart';
import 'features/ratings/ratings_repository.dart';
import 'features/rides/live_track.dart';
import 'features/rides/ride_controllers.dart';
import 'features/rides/rides_repository.dart';
import 'features/safety/safety_repository.dart';
import 'features/safety/sos_controller.dart';
import 'features/student/student_home.dart';
import 'features/verification/verification_controller.dart';
import 'features/verification/verification_repository.dart';
import 'shared/theme.dart';

/// Root widget. One Flutter app, four role experiences.
class StclApp extends StatelessWidget {
  const StclApp({required this.client, this.live, super.key});

  final ApiClient client;

  /// Where live tracking comes from; the real socket unless a test swaps it.
  final LiveTrackSource? live;

  @override
  Widget build(BuildContext context) {
    final repository = RidesRepository(client);
    final safety = SafetyRepository(client);
    final notifications = NotificationsRepository(client);
    final guardians = GuardianRepository(client);
    final payments = PaymentsRepository(client);
    final verification = VerificationRepository(client);
    final complaints = ComplaintsRepository(client);
    final commute = CommuteRepository(client);
    final ratings = RatingsRepository(client);
    final liveTracking = live ?? SocketLiveTrackSource(client);

    // Both ride controllers are provided at the root so a role shell can be
    // swapped without re-wiring dependencies. Each only fetches once its own
    // screen mounts, so the unused one costs nothing.
    // Session sits above everything and lives as long as the app. Every
    // other controller holds one user's data, so the whole set is rebuilt
    // whenever the signed-in user changes (Session.epoch): the next user can
    // never be shown the last one's cab, rides or payments while their own
    // are loading. Rebuilding the MaterialApp also closes any open screen.
    return Provider<LiveTrackSource>.value(
      value: liveTracking,
      child: ChangeNotifierProvider(
        // Resumes a sign-in saved by an earlier launch, if main() loaded one.
        create: (_) => Session(client: client)..restore(),
        child: Builder(
          builder: (context) => MultiProvider(
            key: ValueKey(context.select<Session, int>((s) => s.epoch)),
            providers: [
              ChangeNotifierProvider(
                create: (_) => StudentRidesController(repository),
              ),
              ChangeNotifierProvider(
                create: (_) => DriverRidesController(repository),
              ),
              ChangeNotifierProvider(
                create: (_) =>
                    RideTrackingController(repository, live: liveTracking),
              ),
              ChangeNotifierProvider(create: (_) => SosController(safety)),
              ChangeNotifierProvider(
                create: (_) => NotificationsController(notifications),
              ),
              ChangeNotifierProvider(
                  create: (_) => GuardianController(guardians)),
              ChangeNotifierProvider(
                  create: (_) => PaymentsController(payments)),
              ChangeNotifierProvider(
                create: (_) => SubscriptionsController(payments),
              ),
              ChangeNotifierProvider(
                create: (_) => VerificationController(verification),
              ),
              ChangeNotifierProvider(
                create: (_) => ComplaintsController(complaints),
              ),
              ChangeNotifierProvider(
                create: (_) => DriverCommuteController(commute),
              ),
              ChangeNotifierProvider(
                create: (_) => DriverPerformanceController(commute),
              ),
              ChangeNotifierProvider(
                create: (_) => RatingsController(ratings),
              ),
            ],
            child: MaterialApp(
              title: 'STCL',
              debugShowCheckedModeBanner: false,
              theme: buildTheme(Brightness.light),
              darkTheme: buildTheme(Brightness.dark),
              home: const _RoleGate(),
            ),
          ),
        ),
      ),
    );
  }
}

/// Chooses the shell for the signed-in role, or shows sign-in.
class _RoleGate extends StatelessWidget {
  const _RoleGate();

  @override
  Widget build(BuildContext context) {
    final session = context.watch<Session>();
    if (session.restoring) return const _RestoringScreen();
    if (session.restoreError != null) {
      return _RestoreFailedScreen(message: session.restoreError!);
    }
    // A session can end on any screen. No route is popped here: the epoch
    // change above rebuilds the MaterialApp, which closes every open screen.
    if (!session.isSignedIn) return const SignInScreen();

    final (title, body) = switch (session.role!) {
      Role.student => ('STCL Student', const StudentHome()),
      Role.driver => ('STCL Driver', const DriverHome()),
      Role.guardian => ('STCL Guardian', const GuardianHome()),
      // An ADMIN signs in through the React web panel, not the mobile app.
      Role.admin => ('STCL', const _AdminRedirectNotice()),
    };

    return Scaffold(
      appBar: AppBar(
        title: Text(title),
        actions: [
          // Every role has an inbox, so the bell is in the shared shell.
          const NotificationBell(),
          IconButton(
            tooltip: 'Sign out',
            onPressed: context.read<Session>().signOut,
            icon: const Icon(Icons.logout),
          ),
        ],
      ),
      body: body,
    );
  }
}

/// Shown for the moment a saved sign-in is checked at launch.
class _RestoringScreen extends StatelessWidget {
  const _RestoringScreen();

  @override
  Widget build(BuildContext context) {
    return const Scaffold(
      body: Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            CircularProgressIndicator(),
            SizedBox(height: 16),
            Text('Signing you back in…'),
          ],
        ),
      ),
    );
  }
}

/// A saved sign-in could not be checked because the backend was unreachable.
///
/// Nothing says the sign-in is invalid, so it is kept: Retry tries it again,
/// and only "Sign in again" throws it away.
class _RestoreFailedScreen extends StatelessWidget {
  const _RestoreFailedScreen({required this.message});

  final String message;

  @override
  Widget build(BuildContext context) {
    final session = context.read<Session>();
    return Scaffold(
      body: Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(Icons.cloud_off_outlined, size: 40),
              const SizedBox(height: 12),
              Text(message, textAlign: TextAlign.center),
              const SizedBox(height: 20),
              FilledButton(
                key: const Key('restore-retry'),
                onPressed: session.restore,
                child: const Text('Retry'),
              ),
              const SizedBox(height: 8),
              TextButton(
                key: const Key('restore-sign-in'),
                onPressed: session.signOut,
                child: const Text('Sign in again'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _AdminRedirectNotice extends StatelessWidget {
  const _AdminRedirectNotice();

  @override
  Widget build(BuildContext context) {
    return const Center(
      child: Padding(
        padding: EdgeInsets.all(24),
        child: Text(
          'Admin accounts use the STCL web panel, not the mobile app. Sign in '
          'there with the same phone number and password.',
          textAlign: TextAlign.center,
        ),
      ),
    );
  }
}

/// Phone + password sign-in against the Django backend.
class SignInScreen extends StatefulWidget {
  const SignInScreen({super.key});

  @override
  State<SignInScreen> createState() => _SignInScreenState();
}

class _SignInScreenState extends State<SignInScreen> {
  final _formKey = GlobalKey<FormState>();
  final _phone = TextEditingController();
  final _password = TextEditingController();

  @override
  void dispose() {
    _phone.dispose();
    _password.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!_formKey.currentState!.validate()) return;
    await context.read<Session>().signIn(
          phone: _phone.text.trim(),
          password: _password.text,
        );
  }

  @override
  Widget build(BuildContext context) {
    final session = context.watch<Session>();
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 380),
              child: Form(
                key: _formKey,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      'STCL',
                      style: Theme.of(context).textTheme.displaySmall,
                      textAlign: TextAlign.center,
                    ),
                    const SizedBox(height: 4),
                    Text(
                      'Student Commute and Logistics',
                      style: Theme.of(context).textTheme.bodyMedium,
                      textAlign: TextAlign.center,
                    ),
                    const SizedBox(height: 32),
                    TextFormField(
                      controller: _phone,
                      keyboardType: TextInputType.phone,
                      decoration: const InputDecoration(
                        labelText: 'Phone number',
                        border: OutlineInputBorder(),
                      ),
                      validator: (value) =>
                          (value == null || value.trim().isEmpty)
                              ? 'Enter your phone number'
                              : null,
                    ),
                    const SizedBox(height: 12),
                    TextFormField(
                      controller: _password,
                      obscureText: true,
                      decoration: const InputDecoration(
                        labelText: 'Password',
                        border: OutlineInputBorder(),
                      ),
                      validator: (value) => (value == null || value.isEmpty)
                          ? 'Enter your password'
                          : null,
                    ),
                    if (session.error != null) ...[
                      const SizedBox(height: 12),
                      Text(
                        session.error!,
                        style: TextStyle(
                          color: Theme.of(context).colorScheme.error,
                        ),
                      ),
                    ],
                    const SizedBox(height: 20),
                    FilledButton(
                      onPressed: session.busy ? null : _submit,
                      child: Text(session.busy ? 'Signing in…' : 'Sign in'),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
