import 'package:flutter/material.dart';

/// STCL app theme. One seed colour drives both light and dark schemes.
const Color stclSeed = Color(0xFF1D4ED8);

ThemeData buildTheme(Brightness brightness) {
  return ThemeData(
    useMaterial3: true,
    colorScheme: ColorScheme.fromSeed(
      seedColor: stclSeed,
      brightness: brightness,
    ),
    appBarTheme: const AppBarTheme(centerTitle: false),
  );
}
