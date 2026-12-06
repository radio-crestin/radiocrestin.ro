import 'dart:async';

import 'package:flutter/material.dart';

/// One line of text that slides to its end when it is longer than its room.
///
/// As on Apple TV (`MarqueeText.swift`): 1 s after a text shows, a long one
/// slides to its end at 30 dp a second, waits 2 s, comes back, and waits
/// 15 s before the next pass. A text that fits stands still. The text is
/// clipped to its room; nothing around it moves.
class TvMarqueeText extends StatefulWidget {
  const TvMarqueeText(this.text, {super.key, required this.style});

  final String text;
  final TextStyle style;

  static const _startDelay = Duration(seconds: 1);
  static const _pause = Duration(seconds: 15);
  static const _rest = Duration(seconds: 2);
  static const _back = Duration(milliseconds: 600);
  static const double _speed = 30;

  @override
  State<TvMarqueeText> createState() => _TvMarqueeTextState();
}

class _TvMarqueeTextState extends State<TvMarqueeText>
    with SingleTickerProviderStateMixin {
  late final AnimationController _controller = AnimationController(vsync: this);
  Timer? _wait;
  double _overflow = 0;

  @override
  void didUpdateWidget(TvMarqueeText old) {
    super.didUpdateWidget(old);
    if (old.text != widget.text || old.style != widget.style) _stop();
  }

  @override
  void dispose() {
    _wait?.cancel();
    _controller.dispose();
    super.dispose();
  }

  void _stop() {
    _wait?.cancel();
    _wait = null;
    _controller.value = 0;
    _overflow = 0;
  }

  /// Starts the passes for an [overflow] it was not yet started for.
  void _follow(double overflow) {
    if ((overflow - _overflow).abs() < 1) return;
    _stop();
    _overflow = overflow;
    if (overflow > 1) _schedule(TvMarqueeText._startDelay);
  }

  void _schedule(Duration after) {
    _wait = Timer(after, () async {
      if (!mounted) return;
      final ms = (_overflow / TvMarqueeText._speed * 1000).round();
      try {
        await _controller.animateTo(1,
            duration: Duration(milliseconds: ms), curve: Curves.linear);
        await Future<void>.delayed(TvMarqueeText._rest);
        if (!mounted) return;
        await _controller.animateBack(0,
            duration: TvMarqueeText._back, curve: Curves.easeInOut);
      } on TickerCanceled {
        return;
      }
      if (mounted && _overflow > 1) _schedule(TvMarqueeText._pause);
    });
  }

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(builder: (context, constraints) {
      final painter = TextPainter(
        text: TextSpan(text: widget.text, style: widget.style),
        maxLines: 1,
        textDirection: TextDirection.ltr,
        textScaler: MediaQuery.textScalerOf(context),
      )..layout();
      final overflow = painter.width - constraints.maxWidth;
      final height = painter.height;
      painter.dispose();
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) _follow(overflow);
      });
      return SizedBox(
        height: height,
        width: constraints.maxWidth,
        child: ClipRect(
          child: OverflowBox(
            alignment: Alignment.centerLeft,
            maxWidth: double.infinity,
            child: AnimatedBuilder(
              animation: _controller,
              builder: (context, child) => Transform.translate(
                offset: Offset(-_controller.value * _overflow.clamp(0, 1e6),
                    0),
                child: child,
              ),
              child: Text(widget.text,
                  style: widget.style, maxLines: 1, softWrap: false),
            ),
          ),
        ),
      );
    });
  }
}
