import 'dart:async';

import 'package:flutter/material.dart';

/// One line of text that slides to its end when it is longer than its room.
///
/// As on Apple TV (`MarqueeText.swift`): [startDelay] after a text shows, a
/// long one slides to its end at 30 dp a second, waits 2 s, comes back, and
/// waits 15 s before the next pass. A text that fits stands still. Between
/// passes a long text is clipped to its room or, with [truncatesAtRest],
/// ends in "…" there; nothing around it moves.
class TvMarqueeText extends StatefulWidget {
  const TvMarqueeText(
    this.text, {
    super.key,
    required this.style,
    this.startDelay = const Duration(seconds: 1),
    this.truncatesAtRest = false,
  });

  final String text;
  final TextStyle style;

  /// Before the first pass: a moment to take in the start.
  final Duration startDelay;

  /// "…" at the room's edge between passes, rather than a cut letter.
  final bool truncatesAtRest;

  /// The "…" fading into the rest of the line, and back.
  static const _ellipsisFade = Duration(milliseconds: 250);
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

  /// A pass runs: the whole line shows, sliding.
  bool _passing = false;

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
    _passing = false;
  }

  /// Starts the passes for an [overflow] it was not yet started for.
  void _follow(double overflow) {
    if ((overflow - _overflow).abs() < 1) return;
    _stop();
    _overflow = overflow;
    if (overflow > 1) _schedule(widget.startDelay);
  }

  void _setPassing(bool passing) {
    if (mounted && _passing != passing) setState(() => _passing = passing);
  }

  void _schedule(Duration after) {
    _wait = Timer(after, () async {
      if (!mounted) return;
      final ms = (_overflow / TvMarqueeText._speed * 1000).round();
      // The "…" gives way to the rest of the line, then it slides.
      _setPassing(true);
      await Future<void>.delayed(TvMarqueeText._ellipsisFade);
      if (!mounted) return;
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
      _setPassing(false);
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
      final truncated = widget.truncatesAtRest && overflow > 1 && !_passing;
      return SizedBox(
        height: height,
        width: constraints.maxWidth,
        child: AnimatedSwitcher(
          duration: TvMarqueeText._ellipsisFade,
          layoutBuilder: (current, previous) => Stack(
            fit: StackFit.expand,
            children: [...previous, if (current != null) current],
          ),
          child: truncated
              ? Align(
                  key: const ValueKey('truncated'),
                  alignment: Alignment.centerLeft,
                  child: Text(widget.text,
                      style: widget.style,
                      maxLines: 1,
                      softWrap: false,
                      overflow: TextOverflow.ellipsis),
                )
              : KeyedSubtree(
                  key: const ValueKey('sliding'),
                  child: _sliding(),
                ),
        ),
      );
    });
  }

  /// The whole line, moved along by the pass within its room.
  Widget _sliding() => ClipRect(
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
        );
}
