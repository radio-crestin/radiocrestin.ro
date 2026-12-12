import 'dart:math' as math;

import 'package:flutter/material.dart';

/// Small bars that rise and fall while the audio plays and settle low when
/// it pauses, as on Apple TV (`PlayingBars.swift`).
///
/// One controller drives a painter: no layout, no layers.
class TvPlayingBars extends StatefulWidget {
  const TvPlayingBars({
    super.key,
    required this.isPlaying,
    this.height = 14,
    this.color = Colors.white,
  });

  final bool isPlaying;
  final double height;
  final Color color;

  @override
  State<TvPlayingBars> createState() => _TvPlayingBarsState();
}

class _TvPlayingBarsState extends State<TvPlayingBars>
    with SingleTickerProviderStateMixin {
  late final AnimationController _controller = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 1400),
  );

  @override
  void initState() {
    super.initState();
    if (widget.isPlaying) _controller.repeat();
  }

  @override
  void didUpdateWidget(TvPlayingBars old) {
    super.didUpdateWidget(old);
    if (widget.isPlaying == old.isPlaying) return;
    if (widget.isPlaying) {
      _controller.repeat();
    } else {
      _controller.stop();
    }
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      width: widget.height * 0.9,
      height: widget.height,
      child: CustomPaint(
        painter: _BarsPainter(
          phase: _controller,
          playing: widget.isPlaying,
          color: widget.color,
        ),
      ),
    );
  }
}

class _BarsPainter extends CustomPainter {
  _BarsPainter({
    required this.phase,
    required this.playing,
    required this.color,
  }) : super(repaint: phase);

  final Animation<double> phase;
  final bool playing;
  final Color color;

  static const _offsets = [0.0, 0.35, 0.7];

  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint()..color = color;
    final barWidth = size.width / 4;
    for (var i = 0; i < 3; i++) {
      final wave = math.sin((phase.value + _offsets[i]) * 2 * math.pi);
      final share = playing ? 0.35 + 0.65 * (wave + 1) / 2 : 0.25;
      final height = size.height * share;
      final left = i * barWidth * 1.5;
      canvas.drawRRect(
        RRect.fromRectAndRadius(
          Rect.fromLTWH(left, size.height - height, barWidth, height),
          Radius.circular(barWidth / 2),
        ),
        paint,
      );
    }
  }

  @override
  bool shouldRepaint(_BarsPainter old) =>
      old.playing != playing || old.color != color;
}
