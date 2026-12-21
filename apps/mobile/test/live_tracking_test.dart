// Live tracking: the socket protocol, the scheduler that chooses between
// push and polling, and the screens that show which one is in use.

import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:stcl_mobile/core/api/api_client.dart';
import 'package:stcl_mobile/features/guardian/guardian_ride_screen.dart';
import 'package:stcl_mobile/features/rides/live_track.dart';
import 'package:stcl_mobile/features/rides/models/ride.dart';
import 'package:stcl_mobile/features/rides/models/ride_track.dart';
import 'package:stcl_mobile/features/student/ride_details_screen.dart';
import 'package:stream_channel/stream_channel.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import 'support/fake_api.dart';
import 'support/harness.dart';
import 'tracking_test.dart' show trackJson;

const _rideId = 'aaaaaaaa-0000-0000-0000-000000000001';

RideTrack track({String state = 'DRIVER_ARRIVING', String lat = '26.8400'}) =>
    RideTrack.fromJson(trackJson(
      state: state,
      stateLabel: state,
      trail: [pingJson(latitude: lat, longitude: '75.5600')],
    ));

// ------------------------------------------------------------------ fakes

/// A live source the test drives by hand: one stream per `watch` call.
class FakeLiveSource implements LiveTrackSource {
  final sockets = <StreamController<LiveEvent>>[];
  final watched = <String>[];
  bool renewResult = true;
  Object? renewError;
  int renewals = 0;

  StreamController<LiveEvent> get current => sockets.last;

  @override
  Stream<LiveEvent> watch(String rideId) {
    watched.add(rideId);
    final socket = StreamController<LiveEvent>();
    sockets.add(socket);
    return socket.stream;
  }

  @override
  Future<bool> renew() async {
    renewals++;
    if (renewError != null) throw renewError!;
    return renewResult;
  }

  void push(RideTrack t) => current.add(LiveSnapshot(t));

  void close(int? code, [String? detail]) {
    current.add(LiveClosed(code, detail));
    unawaited(current.close());
  }
}

/// A WebSocket the test plays the server for.
class FakeChannel with StreamChannelMixin<dynamic> implements WebSocketChannel {
  FakeChannel({Future<void>? ready}) : _ready = ready ?? Future.value();

  final Future<void> _ready;
  final server = StreamController<dynamic>();
  final sent = <Map<String, dynamic>>[];
  int? _closeCode;
  bool clientClosed = false;

  void say(Map<String, dynamic> message) => server.add(jsonEncode(message));

  void hangUp([int? code]) {
    _closeCode = code;
    unawaited(server.close());
  }

  @override
  Future<void> get ready => _ready;
  @override
  Stream<dynamic> get stream => server.stream;
  @override
  WebSocketSink get sink => _Sink(this);
  @override
  int? get closeCode => _closeCode;
  @override
  String? get closeReason => null;
  @override
  String? get protocol => null;
}

class _Sink implements WebSocketSink {
  _Sink(this.channel);
  final FakeChannel channel;

  @override
  void add(dynamic data) =>
      channel.sent.add(jsonDecode(data as String) as Map<String, dynamic>);
  @override
  Future<void> close([int? closeCode, String? closeReason]) async =>
      channel.clientClosed = true;
  @override
  void addError(Object error, [StackTrace? stackTrace]) {}
  @override
  Future<void> addStream(Stream<dynamic> stream) async {}
  @override
  Future<void> get done => Future.value();
}

Future<ApiClient> signedIn(
    {String base = 'http://10.0.2.2:8000/api/v1'}) async {
  final client = ApiClient(httpClient: FakeHttpClient(), baseUrl: base);
  await client.startSession(access: 'ACCESS-1', refresh: 'REFRESH-1');
  return client;
}

Future<void> flush() => Future<void>.delayed(Duration.zero);

void main() {
  // ---------------------------------------------------------------- protocol

  group('SocketLiveTrackSource', () {
    test('connects to the ws URL, authenticates first, and reads snapshots',
        () async {
      final client = await signedIn();
      final channel = FakeChannel();
      Uri? dialled;
      final source = SocketLiveTrackSource(client, connect: (uri) {
        dialled = uri;
        return channel;
      });

      final events = <LiveEvent>[];
      final sub = source.watch(_rideId).listen(events.add);
      await flush();

      expect(dialled.toString(),
          'ws://10.0.2.2:8000/api/v1/rides/$_rideId/track/live/');
      expect(channel.sent.first, {'type': 'auth', 'token': 'ACCESS-1'});

      channel.say({'type': 'track', 'track': trackJson(state: 'IN_PROGRESS')});
      await flush();
      expect((events.single as LiveSnapshot).track.state.name, 'inProgress');
      await sub.cancel();
      expect(channel.clientClosed, isTrue);
    });

    test('https becomes wss', () async {
      final client = await signedIn(base: 'https://api.example.com/api/v1');
      expect(
          client.liveUri('/x/').toString(), 'wss://api.example.com/api/v1/x/');
    });

    test('reports the close code, or the error code the server sent first',
        () async {
      final client = await signedIn();
      final channel = FakeChannel();
      final source = SocketLiveTrackSource(client, connect: (_) => channel);
      final events = <LiveEvent>[];
      source.watch(_rideId).listen(events.add);
      await flush();

      channel.say({'type': 'error', 'code': 4403, 'detail': 'Not permitted.'});
      channel.hangUp(); // a platform that reports no close code
      await flush();
      await flush();

      final closed = events.single as LiveClosed;
      expect(closed.code, 4403);
      expect(closed.detail, 'Not permitted.');
    });

    test('an unreachable server closes with no code, sending nothing',
        () async {
      final client = await signedIn();
      final channel = FakeChannel(ready: Future.error(Exception('refused')));
      final source = SocketLiveTrackSource(client, connect: (_) => channel);
      final events = await source.watch(_rideId).toList();

      expect((events.single as LiveClosed).code, isNull);
      expect(channel.sent, isEmpty);
    });

    test('with no token it does not even connect', () async {
      final client =
          ApiClient(httpClient: FakeHttpClient(), baseUrl: '/api/v1');
      var dialled = false;
      final source = SocketLiveTrackSource(client, connect: (_) {
        dialled = true;
        return FakeChannel();
      });
      final events = await source.watch(_rideId).toList();

      expect((events.single as LiveClosed).code, LiveClosed.unauthenticated);
      expect(dialled, isFalse);
    });

    test('pings an idle socket so proxies keep it open', () async {
      final client = await signedIn();
      final channel = FakeChannel();
      final source = SocketLiveTrackSource(client,
          connect: (_) => channel, keepAlive: const Duration(milliseconds: 20));
      final sub = source.watch(_rideId).listen((_) {});
      await Future<void>.delayed(const Duration(milliseconds: 70));
      await sub.cancel();

      expect(channel.sent.where((m) => m['type'] == 'ping').length,
          greaterThanOrEqualTo(2));
    });
  });

  group('ApiClient.renewAccess', () {
    test('a refused refresh ends the session, as a 401 would', () async {
      final fake = FakeHttpClient()
        ..on('POST', '/auth/token/refresh/', status: 401, body: {});
      final client = fakeApiClient(fake);
      await client.startSession(access: 'A', refresh: 'R');
      var expired = false;
      client.onSessionExpired = () => expired = true;

      expect(await client.renewAccess(), isFalse);
      expect(client.hasSession, isFalse);
      expect(expired, isTrue);
    });

    test('a granted refresh hands over a new token', () async {
      final fake = FakeHttpClient()
        ..on('POST', '/auth/token/refresh/', body: {'access': 'NEW'});
      final client = fakeApiClient(fake);
      await client.startSession(access: 'OLD', refresh: 'R');

      expect(await client.renewAccess(), isTrue);
      expect(client.accessToken, 'NEW');
    });
  });

  // ---------------------------------------------------------------- scheduler

  group('TrackingScheduler', () {
    late FakeLiveSource live;
    late int polls;
    late List<RideTrack> pushed;
    late List<int> refusals;
    RideTrack? nextPoll;
    final made = <TrackingScheduler>[];

    /// Timers are checked before tear-down runs, so each test disposes its
    /// schedulers at the end of its own body.
    void schedulerTest(String name, Future<void> Function(WidgetTester) body) {
      testWidgets(name, (tester) async {
        await body(tester);
        for (final s in made) {
          s.dispose();
        }
        made.clear();
      });
    }

    TrackingScheduler build(WidgetTester tester) {
      live = FakeLiveSource();
      polls = 0;
      pushed = [];
      refusals = [];
      nextPoll = track();
      final scheduler = TrackingScheduler(
        poll: (_) async {
          polls++;
          return nextPoll;
        },
        onTrack: pushed.add,
        onRefused: (code, _) => refusals.add(code),
        live: live,
      );
      made.add(scheduler);
      return scheduler;
    }

    schedulerTest('polls at once and opens the socket', (tester) async {
      final s = build(tester)..start(_rideId);
      await tester.pump();
      expect(polls, 1);
      expect(live.watched, [_rideId]);
      expect(s.mode, TrackingMode.polling);
    });

    schedulerTest('a push goes live and slows polling to the safety net',
        (tester) async {
      final s = build(tester)..start(_rideId);
      await tester.pump();
      live.push(track(lat: '26.85'));
      await tester.pump();
      expect(s.mode, TrackingMode.live);
      expect(pushed.single.latest!.latitude, '26.85');

      await tester.pump(const Duration(seconds: 29));
      expect(polls, 1, reason: 'no 4 s polling while live');
      await tester.pump(const Duration(seconds: 2));
      expect(polls, 2, reason: 'the 30 s safety net still runs');
    });

    schedulerTest(
        'a dropped socket falls back to fast polling and reconnects with '
        'backoff', (tester) async {
      final s = build(tester)..start(_rideId);
      await tester.pump();
      live.push(track());
      await tester.pump();

      live.close(null);
      await tester.pump();
      expect(s.mode, TrackingMode.polling);
      await tester.pump(const Duration(seconds: 4));
      expect(polls, 2, reason: 'fast polling is back');
      expect(live.watched, hasLength(2), reason: 'retried after 2 s');

      live.close(null);
      await tester.pump();
      await tester.pump(const Duration(seconds: 3));
      expect(live.watched, hasLength(2), reason: 'second wait is 4 s');
      await tester.pump(const Duration(seconds: 2));
      expect(live.watched, hasLength(3));

      live.push(track());
      await tester.pump();
      expect(s.mode, TrackingMode.live, reason: 'back to live');
    });

    schedulerTest('an expired token is renewed and the socket reopened at once',
        (tester) async {
      build(tester).start(_rideId);
      await tester.pump();
      live.push(track());
      await tester.pump();

      live.close(LiveClosed.unauthenticated);
      await tester.pump();
      await tester.pump();
      expect(live.renewals, 1);
      expect(live.watched, hasLength(2), reason: 'no backoff wait');
    });

    schedulerTest('renewal is not retried in a loop without a snapshot between',
        (tester) async {
      build(tester).start(_rideId);
      await tester.pump();
      live.close(LiveClosed.unauthenticated);
      await tester.pump();
      await tester.pump();
      expect(live.watched, hasLength(2));

      live.close(LiveClosed.unauthenticated);
      await tester.pump();
      await tester.pump();
      expect(live.renewals, 1, reason: 'second 4401 backs off instead');
      expect(live.watched, hasLength(2));
      await tester.pump(const Duration(seconds: 2));
      expect(live.watched, hasLength(3));
    });

    schedulerTest('a refused renewal stops reconnecting', (tester) async {
      build(tester).start(_rideId);
      await tester.pump();
      live.renewResult = false;
      live.close(LiveClosed.unauthenticated);
      await tester.pump(const Duration(seconds: 60));
      expect(live.watched, hasLength(1));
    });

    schedulerTest('renewal while offline retries later', (tester) async {
      build(tester).start(_rideId);
      await tester.pump();
      live.renewError = Exception('offline');
      live.close(LiveClosed.unauthenticated);
      await tester.pump();
      await tester.pump(const Duration(seconds: 2));
      expect(live.watched, hasLength(2));
    });

    for (final code in [LiveClosed.forbidden, LiveClosed.notFound]) {
      schedulerTest('close $code is reported and never retried',
          (tester) async {
        final s = build(tester)..start(_rideId);
        await tester.pump();
        live.close(code);
        await tester.pump(const Duration(seconds: 60));
        expect(refusals, [code]);
        expect(live.watched, hasLength(1));
        expect(s.mode, TrackingMode.polling, reason: 'polling still reports');
      });
    }

    schedulerTest('a finished ride stops everything', (tester) async {
      final s = build(tester)..start(_rideId);
      await tester.pump();
      live.push(track(state: 'COMPLETED'));
      await tester.pump();
      expect(s.mode, TrackingMode.stopped);
      final before = polls;
      await tester.pump(const Duration(minutes: 2));
      expect(polls, before);
      expect(live.watched, hasLength(1));
    });

    schedulerTest('a 1000 close polls once to confirm the end, then stops',
        (tester) async {
      final s = build(tester)..start(_rideId);
      await tester.pump();
      nextPoll = track(state: 'COMPLETED');
      live.close(LiveClosed.finished);
      await tester.pump();
      await tester.pump();
      expect(s.mode, TrackingMode.stopped);
      expect(live.watched, hasLength(1));
    });

    schedulerTest('a new ride drops the old socket and ignores its events',
        (tester) async {
      final s = build(tester)..start(_rideId);
      await tester.pump();
      final first = live.current;

      const other = 'bbbbbbbb-0000-0000-0000-000000000002';
      s.start(other);
      await tester.pump();
      expect(live.watched, [_rideId, other]);
      expect(first.hasListener, isFalse, reason: 'old socket closed');

      // A late snapshot of the first ride must not reach the screen.
      first.add(LiveSnapshot(track(lat: '1.0')));
      await tester.pump();
      expect(pushed, isEmpty);
    });
  });

  // ---------------------------------------------------------------- screens

  group('RideDetailsScreen', () {
    testWidgets('says Live when pushed, and shows the pushed location',
        (tester) async {
      useTallSurface(tester);
      final live = FakeLiveSource();
      final fake = FakeHttpClient()
        ..stubStudent(
          activeRide: rideJson(
            state: 'DRIVER_ARRIVING',
            stateLabel: 'Driver arriving',
            driver: driverJson,
            isTrackable: true,
            allowedTransitions: const ['IN_PROGRESS', 'CANCELLED'],
          ),
        )
        ..on('GET', '/rides/$_rideId/track/',
            body: trackJson(trail: [pingJson(latitude: '26.836132')]));
      await pumpScreen(tester, const RideDetailsScreen(rideId: _rideId),
          fake: fake, live: live);

      expect(find.text('Updating'), findsOneWidget,
          reason: 'polling until the socket delivers');
      final polledBefore =
          fake.calls.where((c) => c == 'GET /rides/$_rideId/track/').length;

      live.push(track(lat: '26.840000'));
      await settle(tester);
      expect(find.text('Live'), findsOneWidget);
      expect(find.textContaining('26.840000'), findsOneWidget);
      expect(fake.calls.where((c) => c == 'GET /rides/$_rideId/track/').length,
          polledBefore,
          reason: 'the move came by push, not by poll');

      live.close(null);
      await settle(tester);
      expect(find.text('Updating'), findsOneWidget, reason: 'fell back');
    });
  });

  group('GuardianRideScreen', () {
    Ride guardianRide() => Ride.fromJson(rideJson(
          state: 'DRIVER_ARRIVING',
          stateLabel: 'Driver arriving',
          student: studentJson,
          isTrackable: true,
        ));

    testWidgets('receives pushes too', (tester) async {
      useTallSurface(tester);
      final live = FakeLiveSource();
      final fake = FakeHttpClient()
        ..on('GET', '/rides/$_rideId/track/', body: trackJson());
      await pumpScreen(tester, GuardianRideScreen(ride: guardianRide()),
          fake: fake, live: live);

      live.push(track(lat: '26.841111'));
      await settle(tester);
      expect(find.text('Live'), findsOneWidget);
      expect(find.textContaining('26.841111'), findsOneWidget);
    });

    testWidgets('a 4403 from the socket shows live location as turned off',
        (tester) async {
      useTallSurface(tester);
      final live = FakeLiveSource();
      final fake = FakeHttpClient()
        ..on('GET', '/rides/$_rideId/track/', body: trackJson());
      await pumpScreen(tester, GuardianRideScreen(ride: guardianRide()),
          fake: fake, live: live);
      expect(find.byKey(const Key('guardian-location-denied')), findsNothing);

      live.close(LiveClosed.forbidden, 'Live location was turned off.');
      await settle(tester);
      expect(find.byKey(const Key('guardian-location-denied')), findsOneWidget);
      expect(find.byKey(const Key('ride-map')), findsNothing);
    });
  });
}
