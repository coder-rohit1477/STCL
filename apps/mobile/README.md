# STCL Mobile

The Flutter app for STCL. **One codebase, three role experiences** — Student,
Driver and Guardian — selected at runtime by `Session.role`. Admins use the React
web panel instead.

See the repository root [`README.md`](../../README.md) and
[`docs/SETUP.md`](../../docs/SETUP.md) for full setup. Quick reference:

```bash
flutter pub get
flutter analyze
flutter test
```

Run against a local backend, picking the host for your target:

```bash
# Android emulator (10.0.2.2 is the host machine, not the emulator)
flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000/api/v1

# iOS simulator
flutter run --dart-define=API_BASE_URL=http://127.0.0.1:8000/api/v1

# Physical device on the same network
flutter run --dart-define=API_BASE_URL=http://<your-LAN-ip>:8000/api/v1
```

See [`.env.example`](.env.example) for every supported `--dart-define`.

## Layout

```
lib/
  main.dart              entry point
  app.dart               StclApp + _RoleGate (role → shell) + SignInScreen
  core/
    config.dart          --dart-define configuration
    api/api_client.dart  JSON client with bearer-token injection
    api/health.dart      backend health model
    domain/generated.dart  GENERATED — see below
  features/
    auth/session.dart    sign-in, token handling, role state
    student/  driver/  guardian/   per-role shells
  shared/
    theme.dart           Material 3 theme (light + dark)
    phase_notice.dart    shared placeholder body
test/
  domain_contract_test.dart   contract matches the backend
  session_test.dart           role routing
  widget_test.dart            app builds, sign-in renders and validates
```

`lib/core/domain/generated.dart` is generated from
`packages/shared/domain.json`. Edit the JSON and run
`python3 scripts/gen_shared.py` from the repo root — never edit the generated
file. It is excluded from analysis in `analysis_options.yaml`.

## Building a binary

`flutter analyze` and `flutter test` need only the Flutter SDK. Producing an
installable app additionally requires:

- **Android** — Android Studio / Android SDK, then `flutter build apk --debug`
- **iOS** — a full Xcode install plus CocoaPods, then `flutter build ios --no-codesign`

Neither toolchain is required to develop or test the Dart code.
