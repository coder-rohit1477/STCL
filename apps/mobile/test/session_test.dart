// Session must map the backend role onto the correct app experience.

import 'package:flutter_test/flutter_test.dart';
import 'package:stcl_mobile/core/domain/generated.dart';

void main() {
  group('role routing', () {
    test('every role has a wire value the backend understands', () {
      for (final role in Role.values) {
        expect(role.wire, isNotEmpty);
        expect(Role.fromWire(role.wire), role);
      }
    });

    test('student and driver are distinct experiences', () {
      expect(Role.student, isNot(Role.driver));
      expect(Role.student.label, 'Student');
      expect(Role.driver.label, 'Driver');
    });
  });
}
