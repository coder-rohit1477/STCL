// Every character the app can draw must be in the font it ships with.
//
// The web build bundles Roboto. A character Roboto lacks (an arrow, a star
// glyph) makes the browser download a Noto font from Google at runtime, and
// offline, as on the Windows demo machine, it is drawn as an empty box. Both
// happened: "★" in the ratings bars and "→" in route labels. This test keeps
// a third from slipping in. Use an Icon for symbols instead.

import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

/// Non-ASCII characters seen to render from the bundled font, with no
/// download, in the browser runs.
const _verified = {
  '…', // ellipsis
  '—', // em dash
  '–', // en dash
  '·', // middle dot
  '₹', // rupee sign
  '’', // apostrophe
  '“', // opening quote
  '”', // closing quote
};

void main() {
  test('app code uses only characters the bundled font can draw', () {
    final offenders = <String>[];
    for (final file in Directory('lib')
        .listSync(recursive: true)
        .whereType<File>()
        .where((f) => f.path.endsWith('.dart'))) {
      final lines = file.readAsLinesSync();
      for (var i = 0; i < lines.length; i++) {
        final line = lines[i].trimLeft();
        if (line.startsWith('//')) continue; // comments are never drawn
        final code = line.split(' // ').first;
        for (final rune in code.runes) {
          final char = String.fromCharCode(rune);
          if (rune > 127 && !_verified.contains(char)) {
            offenders.add('${file.path}:${i + 1}  "$char" '
                '(U+${rune.toRadixString(16).toUpperCase().padLeft(4, '0')})');
          }
        }
      }
    }
    expect(offenders, isEmpty,
        reason: 'Not in the bundled font: use an Icon, or verify it renders '
            'offline and add it to _verified.\n${offenders.join('\n')}');
  });
}
