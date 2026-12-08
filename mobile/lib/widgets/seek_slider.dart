import 'package:flutter/material.dart';

/// A seek bar's [Slider] that ignores the listener until [canSeek] (the
/// media's length is known), without ever turning disabled.
///
/// Flutter 3.47 breaks its semantics tree when a Slider's `onChanged` turns
/// null after a route closed: an assertion in debug builds, and a stale
/// accessibility tree for TalkBack and VoiceOver in release
/// (https://github.com/flutter/flutter/issues/193706). A seek bar turned
/// disabled each time the next clip started, before its length arrived.
class SeekSlider extends StatelessWidget {
  const SeekSlider({
    super.key,
    required this.value,
    required this.max,
    required this.canSeek,
    required this.onChanged,
    required this.onChangeEnd,
  });

  final double value;
  final double max;
  final bool canSeek;
  final ValueChanged<double> onChanged;
  final ValueChanged<double> onChangeEnd;

  @override
  Widget build(BuildContext context) {
    return IgnorePointer(
      ignoring: !canSeek,
      child: Slider(
        value: value,
        max: max,
        // Screen readers adjust it without a touch.
        onChanged: (v) {
          if (canSeek) onChanged(v);
        },
        onChangeEnd: (v) {
          if (canSeek) onChangeEnd(v);
        },
      ),
    );
  }
}
