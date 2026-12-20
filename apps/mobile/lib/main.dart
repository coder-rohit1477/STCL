import 'package:flutter/material.dart';

import 'app.dart';
import 'core/api/api_client.dart';
import 'core/api/token_store.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();

  // Load a sign-in saved by an earlier launch before the first frame, so the
  // app can open straight onto "Signing you back in…" instead of flashing the
  // sign-in screen first.
  final client = ApiClient(tokenStore: await PrefsTokenStore.open());
  await client.restoreSession();

  runApp(StclApp(client: client));
}
