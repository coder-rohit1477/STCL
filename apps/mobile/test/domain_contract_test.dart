// The generated Dart contract must agree with the backend state machine.

import 'package:flutter_test/flutter_test.dart';
import 'package:stcl_mobile/core/domain/generated.dart';

void main() {
  group('shared domain contract', () {
    test('exposes all four STCL roles', () {
      expect(
        Role.values.map((r) => r.wire).toList(),
        ['STUDENT', 'DRIVER', 'ADMIN', 'GUARDIAN'],
      );
    });

    test('exposes the six SRS ride states in order', () {
      expect(
        RideState.values.map((s) => s.wire).toList(),
        [
          'REQUESTED',
          'ACCEPTED',
          'DRIVER_ARRIVING',
          'IN_PROGRESS',
          'COMPLETED',
          'CANCELLED',
        ],
      );
    });

    test('allows the happy path', () {
      expect(canTransition(RideState.requested, RideState.accepted), isTrue);
      expect(
        canTransition(RideState.accepted, RideState.driverArriving),
        isTrue,
      );
      expect(
        canTransition(RideState.driverArriving, RideState.inProgress),
        isTrue,
      );
      expect(canTransition(RideState.inProgress, RideState.completed), isTrue);
    });

    test('rejects skipped and reversed transitions', () {
      expect(canTransition(RideState.requested, RideState.inProgress), isFalse);
      expect(canTransition(RideState.completed, RideState.requested), isFalse);
      expect(canTransition(RideState.cancelled, RideState.accepted), isFalse);
      expect(canTransition(RideState.inProgress, RideState.cancelled), isFalse);
    });

    test('treats COMPLETED and CANCELLED as terminal', () {
      expect(
        terminalRideStates,
        [RideState.completed, RideState.cancelled],
      );
      for (final state in terminalRideStates) {
        expect(rideTransitions[state], isEmpty);
      }
    });

    test('fromWire round-trips and rejects unknown values', () {
      expect(RideState.fromWire('IN_PROGRESS'), RideState.inProgress);
      expect(Role.fromWire('GUARDIAN'), Role.guardian);
      expect(() => RideState.fromWire('TELEPORTED'), throwsArgumentError);
    });
  });
}
