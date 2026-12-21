import 'dart:async';
import 'dart:convert';

import 'package:web_socket_channel/web_socket_channel.dart';

import '../../core/api/api_client.dart';
import 'models/ride_track.dart';

/// What a live tracking socket reports.
sealed class LiveEvent {
  const LiveEvent();
}

/// A fresh snapshot: the same payload as `GET /rides/<id>/track/`.
class LiveSnapshot extends LiveEvent {
  const LiveSnapshot(this.track);
  final RideTrack track;
}

/// The socket ended. [code] is the close code (null if the connection never
/// opened or dropped without one); [detail] the server's reason, if it gave
/// one.
class LiveClosed extends LiveEvent {
  const LiveClosed(this.code, [this.detail]);
  final int? code;
  final String? detail;

  static const finished = 1000;
  static const badMessage = 4400;
  static const unauthenticated = 4401;
  static const forbidden = 4403;
  static const notFound = 4404;
}

/// A source of live tracking events, one stream per watched ride.
abstract class LiveTrackSource {
  /// Connect and authenticate; emits snapshots until the socket closes, then
  /// one [LiveClosed] and done.
  Stream<LiveEvent> watch(String rideId);

  /// Get a fresh access token after a 4401. True with one in hand.
  Future<bool> renew();
}

typedef SocketConnector = WebSocketChannel Function(Uri uri);

/// The real source: `/api/v1/rides/<id>/track/live/` over a WebSocket.
///
/// The protocol is documented on the backend (`rides/consumers.py`): send
/// the access token as the first message, then read `track` messages.
class SocketLiveTrackSource implements LiveTrackSource {
  SocketLiveTrackSource(
    this._client, {
    SocketConnector? connect,
    this.keepAlive = const Duration(seconds: 25),
  }) : _connect = connect ?? WebSocketChannel.connect;

  final ApiClient _client;
  final SocketConnector _connect;

  /// How often to ping an open socket, so idle proxies do not drop it.
  final Duration keepAlive;

  @override
  Future<bool> renew() => _client.renewAccess();

  @override
  Stream<LiveEvent> watch(String rideId) {
    late final StreamController<LiveEvent> out;
    WebSocketChannel? channel;
    StreamSubscription<Object?>? inbound;
    Timer? pinger;
    int? refusedWith;
    String? refusedDetail;
    var closed = false;

    void finish(int? code, [String? detail]) {
      if (closed) return;
      closed = true;
      pinger?.cancel();
      out.add(LiveClosed(code, detail));
      out.close();
    }

    Future<void> open() async {
      final token = _client.accessToken;
      if (token == null) {
        finish(LiveClosed.unauthenticated, 'Not signed in.');
        return;
      }
      try {
        channel = _connect(_client.liveUri('/rides/$rideId/track/live/'));
        await channel!.ready;
      } catch (_) {
        finish(null); // unreachable: the caller falls back to polling
        return;
      }
      if (closed) {
        await channel!.sink.close();
        return;
      }
      channel!.sink.add(jsonEncode({'type': 'auth', 'token': token}));
      pinger = Timer.periodic(keepAlive, (_) {
        channel?.sink.add(jsonEncode({'type': 'ping'}));
      });
      inbound = channel!.stream.listen(
        (data) {
          if (data is! String) return;
          final Object? message;
          try {
            message = jsonDecode(data);
          } on FormatException {
            return;
          }
          if (message is! Map<String, dynamic>) return;
          switch (message['type']) {
            case 'track':
              final track = message['track'];
              if (track is Map<String, dynamic>) {
                out.add(LiveSnapshot(RideTrack.fromJson(track)));
              }
            case 'error':
              // Sent just before the server closes: keep the reason, in case
              // the platform does not report the close code.
              refusedWith = message['code'] as int?;
              refusedDetail = message['detail'] as String?;
          }
        },
        onDone: () => finish(channel?.closeCode ?? refusedWith, refusedDetail),
        onError: (Object _) => finish(refusedWith, refusedDetail),
        cancelOnError: true,
      );
    }

    out = StreamController<LiveEvent>(
      onListen: open,
      onCancel: () async {
        closed = true;
        pinger?.cancel();
        await inbound?.cancel();
        await channel?.sink.close();
      },
    );
    return out.stream;
  }
}

/// How a ride is being followed right now.
enum TrackingMode {
  /// Not watching.
  stopped,

  /// Asking every few seconds: the socket is not open (yet, or any more).
  polling,

  /// The server pushes each change; a slow poll remains as a safety net.
  live,
}

/// Decides how to follow one ride: live over a socket when it can, polling
/// when it cannot, and back to live when the socket returns.
///
/// - Starts polling at once, so the screen fills even before a socket opens.
/// - Once a live snapshot arrives, polling slows to [safetyInterval]: a
///   missed push (a broadcast is best effort) is caught within seconds.
/// - When the socket closes, polling speeds back up to [fastInterval], and
///   the socket is retried with backoff, unless the close says retrying is
///   pointless (not permitted, no such ride, finished).
/// - On 4401 (the access token expired, every few minutes) it renews the
///   token and reconnects at once.
/// - Stops everything once the ride is finished.
class TrackingScheduler {
  TrackingScheduler({
    required this.poll,
    required this.onTrack,
    this.live,
    this.onRefused,
    this.onChange,
    this.fastInterval = const Duration(seconds: 4),
    this.safetyInterval = const Duration(seconds: 30),
    this.maxBackoff = const Duration(seconds: 30),
  });

  /// One poll of the HTTP endpoint; returns the track, or null if it failed.
  final Future<RideTrack?> Function(String rideId) poll;

  /// A snapshot arrived over the socket.
  final void Function(RideTrack track) onTrack;

  /// The socket was refused for good (4403 not permitted, 4404 no such ride).
  final void Function(int code, String? detail)? onRefused;

  /// Mode or freshness changed: repaint.
  final void Function()? onChange;

  final LiveTrackSource? live;
  final Duration fastInterval;
  final Duration safetyInterval;
  final Duration maxBackoff;

  TrackingMode _mode = TrackingMode.stopped;
  String? _rideId;
  Timer? _pollTimer;
  Timer? _retryTimer;
  StreamSubscription<LiveEvent>? _socket;
  int _failures = 0;
  bool _renewedSinceSnapshot = false;
  bool _finished = false;
  bool _disposed = false;
  DateTime? _lastUpdatedAt;

  TrackingMode get mode => _mode;
  String? get rideId => _rideId;

  /// When the latest snapshot arrived, by either route.
  DateTime? get lastUpdatedAt => _lastUpdatedAt;

  void start(String rideId) {
    if (_rideId == rideId && _mode != TrackingMode.stopped) return;
    _halt();
    _rideId = rideId;
    _finished = false;
    _failures = 0;
    _renewedSinceSnapshot = false;
    _setMode(TrackingMode.polling);
    unawaited(pollNow());
    _connect();
  }

  void stop() {
    _halt();
    _setMode(TrackingMode.stopped);
  }

  void dispose() {
    _disposed = true;
    _halt();
  }

  /// Poll once now: a pull-to-refresh, or the safety net's tick.
  Future<RideTrack?> pollNow() async {
    final rideId = _rideId;
    if (rideId == null || _disposed) return null;
    final track = await poll(rideId);
    if (track != null && rideId == _rideId) {
      _lastUpdatedAt = DateTime.now();
      if (track.isFinished) _finish();
      onChange?.call();
    }
    return track;
  }

  // ---------------------------------------------------------------- internals

  void _halt() {
    _pollTimer?.cancel();
    _pollTimer = null;
    _retryTimer?.cancel();
    _retryTimer = null;
    unawaited(_socket?.cancel());
    _socket = null;
  }

  void _finish() {
    _finished = true;
    _halt();
    _setMode(TrackingMode.stopped);
  }

  void _setMode(TrackingMode mode) {
    final changed = mode != _mode;
    _mode = mode;
    _pollTimer?.cancel();
    _pollTimer = null;
    if (mode != TrackingMode.stopped && !_disposed) {
      final every = mode == TrackingMode.live ? safetyInterval : fastInterval;
      _pollTimer = Timer.periodic(every, (_) => unawaited(pollNow()));
    }
    if (changed) onChange?.call();
  }

  void _connect() {
    final source = live;
    final rideId = _rideId;
    if (source == null || rideId == null || _finished || _disposed) return;
    unawaited(_socket?.cancel());
    // Switching ride cancels this subscription, so an event can only ever
    // belong to the ride being watched.
    _socket = source.watch(rideId).listen(_onLive);
  }

  void _onLive(LiveEvent event) {
    if (_disposed) return;
    switch (event) {
      case LiveSnapshot(:final track):
        _failures = 0;
        _renewedSinceSnapshot = false;
        _lastUpdatedAt = DateTime.now();
        onTrack(track);
        if (track.isFinished) {
          _finish();
        } else if (_mode != TrackingMode.live) {
          _setMode(TrackingMode.live);
        } else {
          onChange?.call();
        }
      case LiveClosed(:final code, :final detail):
        _socket = null;
        if (_finished || _mode == TrackingMode.stopped) return;
        _setMode(TrackingMode.polling);
        unawaited(_afterClose(code, detail));
    }
  }

  Future<void> _afterClose(int? code, String? detail) async {
    switch (code) {
      case LiveClosed.finished:
        // The server saw the ride end: one poll confirms it and stops us.
        await pollNow();
      case LiveClosed.forbidden || LiveClosed.notFound:
        onRefused?.call(code!, detail);
      case LiveClosed.badMessage:
        break; // a client bug; polling carries on, retrying would repeat it
      case LiveClosed.unauthenticated when !_renewedSinceSnapshot:
        _renewedSinceSnapshot = true;
        try {
          if (await live!.renew()) {
            _connect();
          }
          // Refused: the session has ended and the app signs out.
        } catch (_) {
          _retryLater(); // offline: try again later
        }
      default:
        _retryLater();
    }
  }

  void _retryLater() {
    if (_finished || _disposed || _mode == TrackingMode.stopped) return;
    _failures++;
    final seconds = 1 << _failures.clamp(1, 5); // 2, 4, 8, 16, 32
    final wait = Duration(seconds: seconds) > maxBackoff
        ? maxBackoff
        : Duration(seconds: seconds);
    _retryTimer?.cancel();
    _retryTimer = Timer(wait, _connect);
  }
}
