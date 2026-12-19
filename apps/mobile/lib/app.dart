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
  const StclApp({required this.client, super.key});

  final ApiClient client;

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

    // Both ride controllers are provided at the root so a role shell can be
    // swapped without re-wiring dependencies. Each only fetches once its own
    // screen mounts, so the unused one costs nothing.
    return MultiProvider(
      providers: [
        ChangeNotifierProvider(create: (_) => Session(client: client)),
        ChangeNotifierProvider(
          create: (_) => StudentRidesController(repository),
        ),
        ChangeNotifierProvider(
          create: (_) => DriverRidesController(repository),
        ),
        ChangeNotifierProvider(
          create: (_) => RideTrackingController(repository),
        ),
        ChangeNotifierProvider(create: (_) => SosController(safety)),
        ChangeNotifierProvider(
          create: (_) => NotificationsController(notifications),
        ),
        ChangeNotifierProvider(create: (_) => GuardianController(guardians)),
        ChangeNotifierProvider(create: (_) => PaymentsController(payments)),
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
      ],
      child: MaterialApp(
        title: 'STCL',
        debugShowCheckedModeBanner: false,
        theme: buildTheme(Brightness.light),
        darkTheme: buildTheme(Brightness.dark),
        home: const _RoleGate(),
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
