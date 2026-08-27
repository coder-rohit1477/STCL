import 'package:flutter/material.dart';

import '../rides/models/ride_track.dart';

/// The route, drawn.
///
/// Two renderers behind one widget, chosen by what the **backend** said:
///
/// * [_GoogleStaticMap] when a Google Maps key is configured, so the image is a
///   genuine Google Static Maps render
/// * [_CanvasMap] otherwise — a hand-drawn route from the normalised geometry
///   the backend supplies
///
/// The fallback is labelled "Preview map" and never claims to be Google. Every
/// position it draws came from a persisted location ping; this widget animates
/// nothing on its own.
class RideMapView extends StatelessWidget {
  const RideMapView({
    required this.map,
    this.height = 220,
    this.pickupLabel = 'Pickup',
    this.dropoffLabel = 'Destination',
    super.key,
  });

  final RideMap map;
  final double height;
  final String pickupLabel;
  final String dropoffLabel;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;

    return ClipRRect(
      borderRadius: BorderRadius.circular(16),
      child: Container(
        key: const Key('ride-map'),
        height: height,
        width: double.infinity,
        color: scheme.surfaceContainerHighest,
        child: Stack(
          fit: StackFit.expand,
          children: [
            if (map.canRenderGoogle)
              _GoogleStaticMap(url: map.staticUrl!, route: map.canvas)
            else
              _CanvasMap(route: map.canvas),
            Positioned(
              left: 10,
              top: 10,
              child: _ModeBadge(isGoogle: map.canRenderGoogle),
            ),
            Positioned(
              left: 10,
              right: 10,
              bottom: 10,
              child: _Legend(
                pickupLabel: pickupLabel,
                dropoffLabel: dropoffLabel,
                hasDriver: map.canvas.driver != null,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// A real Google Static Maps image, with the canvas map as an offline fallback.
class _GoogleStaticMap extends StatelessWidget {
  const _GoogleStaticMap({required this.url, required this.route});

  final String url;
  final CanvasRoute route;

  @override
  Widget build(BuildContext context) {
    return Image.network(
      url,
      key: const Key('google-static-map'),
      fit: BoxFit.cover,
      loadingBuilder: (context, child, progress) =>
          progress == null ? child : const _MapLoading(),
      // If Google cannot be reached, fall back rather than showing a broken
      // image — and the fallback is honest about what it is.
      errorBuilder: (context, error, stack) => _CanvasMap(route: route),
    );
  }
}

class _MapLoading extends StatelessWidget {
  const _MapLoading();

  @override
  Widget build(BuildContext context) => const Center(
        child: SizedBox(
          width: 22,
          height: 22,
          child: CircularProgressIndicator(strokeWidth: 2),
        ),
      );
}

/// The hand-drawn route: a road-like route line, a travelled trail, and markers.
class _CanvasMap extends StatelessWidget {
  const _CanvasMap({required this.route});

  final CanvasRoute route;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return CustomPaint(
      key: const Key('canvas-map'),
      painter: _RoutePainter(
        route: route,
        background: scheme.surfaceContainerHighest,
        grid: scheme.outlineVariant.withValues(alpha: 0.45),
        routeColour: scheme.outline.withValues(alpha: 0.55),
        travelled: scheme.primary,
        pickup: scheme.primary,
        dropoff: scheme.tertiary,
        driver: scheme.primary,
        driverHalo: scheme.primary.withValues(alpha: 0.22),
      ),
    );
  }
}

class _RoutePainter extends CustomPainter {
  _RoutePainter({
    required this.route,
    required this.background,
    required this.grid,
    required this.routeColour,
    required this.travelled,
    required this.pickup,
    required this.dropoff,
    required this.driver,
    required this.driverHalo,
  });

  final CanvasRoute route;
  final Color background;
  final Color grid;
  final Color routeColour;
  final Color travelled;
  final Color pickup;
  final Color dropoff;
  final Color driver;
  final Color driverHalo;

  /// Inset so markers never touch the edge.
  static const double _padding = 26;

  Offset _place(MapPoint point, Size size) => Offset(
        _padding + point.x * (size.width - _padding * 2),
        _padding + point.y * (size.height - _padding * 2),
      );

  @override
  void paint(Canvas canvas, Size size) {
    canvas.drawRect(Offset.zero & size, Paint()..color = background);
    _paintGrid(canvas, size);

    final start = _place(route.pickup, size);
    final end = _place(route.dropoff, size);
    final trail = route.trail.map((point) => _place(point, size)).toList();

    // The whole route, faint.
    canvas.drawPath(
      _routePath([start, ...trail, end]),
      Paint()
        ..color = routeColour
        ..style = PaintingStyle.stroke
        ..strokeWidth = 6
        ..strokeCap = StrokeCap.round
        ..strokeJoin = StrokeJoin.round,
    );

    // The part already travelled, bright.
    if (trail.length > 1) {
      canvas.drawPath(
        _routePath(trail),
        Paint()
          ..color = travelled
          ..style = PaintingStyle.stroke
          ..strokeWidth = 5
          ..strokeCap = StrokeCap.round
          ..strokeJoin = StrokeJoin.round,
      );
    }

    _paintMarker(canvas, start, pickup, filled: true);
    _paintMarker(canvas, end, dropoff, filled: false);

    final at = route.driver;
    if (at != null) {
      final position = _place(at, size);
      canvas.drawCircle(position, 15, Paint()..color = driverHalo);
      canvas.drawCircle(position, 8, Paint()..color = driver);
      canvas.drawCircle(
        position,
        8,
        Paint()
          ..color = background
          ..style = PaintingStyle.stroke
          ..strokeWidth = 2.5,
      );
    }
  }

  /// A gently curved path, so the route reads as a road rather than a chart.
  Path _routePath(List<Offset> points) {
    final path = Path()..moveTo(points.first.dx, points.first.dy);
    for (var index = 1; index < points.length; index++) {
      final previous = points[index - 1];
      final current = points[index];
      final control = Offset(
        (previous.dx + current.dx) / 2,
        previous.dy + (current.dy - previous.dy) * 0.18,
      );
      path.quadraticBezierTo(control.dx, control.dy, current.dx, current.dy);
    }
    return path;
  }

  void _paintGrid(Canvas canvas, Size size) {
    final paint = Paint()
      ..color = grid
      ..strokeWidth = 1;
    const step = 34.0;
    for (var x = step; x < size.width; x += step) {
      canvas.drawLine(Offset(x, 0), Offset(x, size.height), paint);
    }
    for (var y = step; y < size.height; y += step) {
      canvas.drawLine(Offset(0, y), Offset(size.width, y), paint);
    }
  }

  void _paintMarker(
    Canvas canvas,
    Offset at,
    Color colour, {
    required bool filled,
  }) {
    canvas.drawCircle(at, 7, Paint()..color = filled ? colour : background);
    canvas.drawCircle(
      at,
      7,
      Paint()
        ..color = colour
        ..style = PaintingStyle.stroke
        ..strokeWidth = 3,
    );
  }

  @override
  bool shouldRepaint(_RoutePainter old) =>
      old.route.driver != route.driver ||
      old.route.trail.length != route.trail.length ||
      old.route.pickup != route.pickup ||
      old.route.dropoff != route.dropoff;
}

/// Says which renderer is in use. The fallback never borrows Google's name.
class _ModeBadge extends StatelessWidget {
  const _ModeBadge({required this.isGoogle});

  final bool isGoogle;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    return Container(
      key: Key(isGoogle ? 'map-badge-google' : 'map-badge-preview'),
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(
        color: scheme.surface.withValues(alpha: 0.86),
        borderRadius: BorderRadius.circular(999),
      ),
      child: Row(
        children: [
          Icon(
            isGoogle ? Icons.public : Icons.route_outlined,
            size: 12,
            color: scheme.outline,
          ),
          const SizedBox(width: 5),
          Text(
            isGoogle ? 'Google Maps' : 'Preview map',
            style: theme.textTheme.labelSmall?.copyWith(color: scheme.outline),
          ),
        ],
      ),
    );
  }
}

class _Legend extends StatelessWidget {
  const _Legend({
    required this.pickupLabel,
    required this.dropoffLabel,
    required this.hasDriver,
  });

  final String pickupLabel;
  final String dropoffLabel;
  final bool hasDriver;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
      decoration: BoxDecoration(
        color: scheme.surface.withValues(alpha: 0.86),
        borderRadius: BorderRadius.circular(10),
      ),
      child: Row(
        children: [
          _Dot(colour: scheme.primary),
          const SizedBox(width: 5),
          Flexible(
            child: Text(
              pickupLabel,
              overflow: TextOverflow.ellipsis,
              style: theme.textTheme.labelSmall,
            ),
          ),
          const SizedBox(width: 12),
          _Dot(colour: scheme.tertiary),
          const SizedBox(width: 5),
          Flexible(
            child: Text(
              dropoffLabel,
              overflow: TextOverflow.ellipsis,
              style: theme.textTheme.labelSmall,
            ),
          ),
          if (hasDriver) ...[
            const SizedBox(width: 12),
            Icon(Icons.navigation, size: 12, color: scheme.primary),
            const SizedBox(width: 4),
            Text('Driver', style: theme.textTheme.labelSmall),
          ],
        ],
      ),
    );
  }
}

class _Dot extends StatelessWidget {
  const _Dot({required this.colour});

  final Color colour;

  @override
  Widget build(BuildContext context) => Container(
        width: 8,
        height: 8,
        decoration: BoxDecoration(shape: BoxShape.circle, color: colour),
      );
}
