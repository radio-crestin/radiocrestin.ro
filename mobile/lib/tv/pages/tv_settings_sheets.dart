import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'package:qr_flutter/qr_flutter.dart';

import '../tv_theme.dart';
import '../widgets/tv_focusable.dart';
import '../widgets/tv_sheet.dart';

/// One choice of a [showTvChoiceSheet].
class TvChoice<T> {
  const TvChoice(this.value, this.label, [this.detail]);

  final T value;
  final String label;
  final String? detail;
}

/// A setting's choices on their own, as Apple TV's `ChoiceSheet`: its
/// title and what it does, one row per choice with a check by the chosen
/// one (which has the focus), and "Anulează". A press chooses and closes.
Future<void> showTvChoiceSheet<T>(
  BuildContext context, {
  required String title,
  required String explanation,
  required List<TvChoice<T>> choices,
  required T selected,
  required ValueChanged<T> onChoose,
}) async {
  final chosen = await showTvSheet<TvChoice<T>>(
    context,
    builder: (context) => TvSheetPanel(
      width: 480,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          TvSheetHeading(title: title, explanation: explanation),
          const SizedBox(height: 14),
          ConstrainedBox(
            constraints: const BoxConstraints(maxHeight: 300),
            child: ListView(
              shrinkWrap: true,
              clipBehavior: Clip.none,
              padding: const EdgeInsets.symmetric(vertical: 4),
              children: [
                for (final choice in choices)
                  _ChoiceRow(
                    label: choice.label,
                    detail: choice.detail,
                    isChosen: choice.value == selected,
                    onSelect: () => Navigator.of(context).pop(choice),
                  ),
              ],
            ),
          ),
          const SizedBox(height: 12),
          Align(
            alignment: Alignment.centerLeft,
            child: TvPillButton(
              label: 'Anulează',
              onPressed: () => Navigator.of(context).pop(),
            ),
          ),
        ],
      ),
    ),
  );
  if (chosen != null) onChoose(chosen.value);
}

class _ChoiceRow extends StatelessWidget {
  const _ChoiceRow({
    required this.label,
    required this.detail,
    required this.isChosen,
    required this.onSelect,
  });

  final String label;
  final String? detail;
  final bool isChosen;
  final VoidCallback onSelect;

  @override
  Widget build(BuildContext context) {
    return TvFocusable(
      autofocus: isChosen,
      onSelect: onSelect,
      scrollIntoView: true,
      semanticLabel: label,
      builder: (context, focused, _) {
        final ink = focused ? const Color(0xFF1C1C1E) : Colors.white;
        return Padding(
          padding: const EdgeInsets.only(bottom: 6),
          child: AnimatedContainer(
            duration: TvLook.focusChange,
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 9),
            decoration: BoxDecoration(
              color: focused ? Colors.white : const Color(0x1AFFFFFF),
              borderRadius: BorderRadius.circular(10),
            ),
            child: Row(
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(label,
                          style: TextStyle(
                              color: ink,
                              fontSize: 14,
                              fontWeight: FontWeight.w600)),
                      if (detail != null)
                        Text(detail!,
                            style: TextStyle(
                                color: ink.withValues(alpha: 0.7),
                                fontSize: 11)),
                    ],
                  ),
                ),
                if (isChosen)
                  Icon(Icons.check_rounded,
                      size: 18, color: focused ? TvColors.primary : ink),
              ],
            ),
          ),
        );
      },
    );
  }
}

/// A question with two answers, the cautious one first in focus.
Future<bool> showTvConfirm(
  BuildContext context, {
  required String title,
  required String message,
  required String confirm,
}) async {
  final ok = await showTvSheet<bool>(
    context,
    builder: (context) => TvSheetPanel(
      width: 440,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          TvSheetHeading(title: title, explanation: message),
          const SizedBox(height: 18),
          Row(
            children: [
              TvPillButton(
                label: 'Anulează',
                autofocus: true,
                onPressed: () => Navigator.of(context).pop(false),
              ),
              const SizedBox(width: 10),
              TvPillButton(
                label: confirm,
                onPressed: () => Navigator.of(context).pop(true),
              ),
            ],
          ),
        ],
      ),
    ),
  );
  return ok ?? false;
}

/// A QR code to open [url] on the phone, with its heading and "Gata".
Future<void> showTvQrSheet(
  BuildContext context, {
  required String title,
  required String url,
  required String caption,
  String? detail,
}) {
  return showTvSheet(
    context,
    barrier: const Color(0xD9000000),
    builder: (context) => TvSheetPanel(
      width: 400,
      // Left-aligned as every sheet: the user found centred descriptions
      // in Settings odd ("it should be on the left").
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(title,
              style: const TextStyle(
                  color: Colors.white,
                  fontSize: 20,
                  fontWeight: FontWeight.w800)),
          const SizedBox(height: 14),
          Container(
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(
              color: Colors.white,
              borderRadius: BorderRadius.circular(12),
            ),
            child: QrImageView(
              data: url,
              size: 180,
              padding: EdgeInsets.zero,
              semanticsLabel: 'Cod QR pentru $title',
            ),
          ),
          const SizedBox(height: 12),
          Text(caption,
              style:
                  const TextStyle(color: TvColors.textSecondary, fontSize: 12)),
          if (detail != null) ...[
            const SizedBox(height: 4),
            Text(detail,
                style: const TextStyle(
                    color: TvColors.textTertiary, fontSize: 11)),
          ],
          const SizedBox(height: 16),
          TvDoneButton(
            isOnlyControl: true,
            onPressed: () => Navigator.of(context).pop(),
          ),
        ],
      ),
    ),
  );
}

/// A legal page of the website, read on the TV: its text fetched from the
/// page, paragraph by paragraph (each takes the focus, so the remote reads
/// down the page), with "Gata" and a QR code to read it on the phone.
/// Apple TV's `LegalTextSheet`.
Future<void> showTvLegalText(
  BuildContext context, {
  required String title,
  required String url,
}) {
  return Navigator.of(context).push(PageRouteBuilder<void>(
    opaque: true,
    transitionDuration: const Duration(milliseconds: 200),
    pageBuilder: (context, _, __) => _LegalText(title: title, url: url),
    transitionsBuilder: (context, animation, _, child) => SlideTransition(
      position: Tween(begin: const Offset(0, 0.05), end: Offset.zero)
          .animate(animation),
      child: child,
    ),
  ));
}

/// A heading or a paragraph of a legal page.
typedef _LegalBlock = ({bool isHeading, String text});

class _LegalText extends StatefulWidget {
  const _LegalText({required this.title, required this.url});

  final String title;
  final String url;

  @override
  State<_LegalText> createState() => _LegalTextState();
}

class _LegalTextState extends State<_LegalText> {
  List<_LegalBlock>? _blocks;
  final _done = FocusNode(debugLabel: 'legal-done');
  final _firstParagraph = FocusNode(debugLabel: 'legal-first');

  @override
  void dispose() {
    _done.dispose();
    _firstParagraph.dispose();
    super.dispose();
  }

  /// The text came while "Gata" held the focus for it: the page opens on
  /// its first paragraph, as if it had been there from the start.
  void _focusText() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && _done.hasFocus) _firstParagraph.requestFocus();
    });
  }
  bool _failed = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final response = await http
          .get(Uri.parse(widget.url))
          .timeout(const Duration(seconds: 15));
      final blocks = response.statusCode == 200
          ? _parse(response.body)
          : const <_LegalBlock>[];
      if (!mounted) return;
      setState(() => blocks.isEmpty ? _failed = true : _blocks = blocks);
      if (blocks.isNotEmpty) _focusText();
    } catch (_) {
      if (mounted) setState(() => _failed = true);
    }
  }

  /// A tag's name ends at a space or `>`: `<li` is not `<link`.
  static final _tags = RegExp(r'<(h2|h3|p|li)(?:\s[^>]*)?>(.*?)</\1>',
      caseSensitive: false, dotAll: true);
  static final _main =
      RegExp(r'<main\b[^>]*>.*</main>', caseSensitive: false, dotAll: true);
  static final _code = RegExp(r'<(script|style)\b.*?</\1>',
      caseSensitive: false, dotAll: true);

  /// The page's own text: its `<main>` (the whole page if it has none),
  /// without scripts or styles, so the head's code never shows.
  static String _text(String page) =>
      (_main.firstMatch(page)?.group(0) ?? page).replaceAll(_code, '');

  static List<_LegalBlock> _parse(String page) => [
        for (final match in _tags.allMatches(_text(page)))
          if (_plain(match.group(2)!) case final text when text.isNotEmpty)
            (
              isHeading: match.group(1)!.toLowerCase().startsWith('h'),
              text: match.group(1)!.toLowerCase() == 'li' ? '• $text' : text,
            ),
      ];

  static String _plain(String fragment) => fragment
      .replaceAll(RegExp(r'<[^>]+>'), '')
      .replaceAll('&amp;', '&')
      .replaceAll('&nbsp;', ' ')
      .replaceAll('&quot;', '"')
      .replaceAll('&#39;', "'")
      .replaceAll('&lt;', '<')
      .replaceAll('&gt;', '>')
      .replaceAll(RegExp(r'\s+'), ' ')
      .trim();

  @override
  Widget build(BuildContext context) {
    return Material(
      color: const Color(0xFF0B0B0D),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(40, 34, 40, 0),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(widget.title,
                      style: const TextStyle(
                          color: Colors.white,
                          fontSize: 24,
                          fontWeight: FontWeight.w800)),
                  const SizedBox(height: 10),
                  Expanded(child: _content()),
                ],
              ),
            ),
            const SizedBox(width: 40),
            SizedBox(
              width: 170,
              child: Column(
                children: [
                  const SizedBox(height: 44),
                  // The text takes the focus once it is in; until then,
                  // or when it can't come, "Gata" is all there is.
                  TvDoneButton(
                    isOnlyControl: true,
                    focusNode: _done,
                    onPressed: () => Navigator.of(context).pop(),
                  ),
                  const SizedBox(height: 16),
                  Container(
                    padding: const EdgeInsets.all(8),
                    decoration: BoxDecoration(
                      color: Colors.white,
                      borderRadius: BorderRadius.circular(10),
                    ),
                    child: QrImageView(
                      data: widget.url,
                      size: 120,
                      padding: EdgeInsets.zero,
                      semanticsLabel: 'Cod QR pentru ${widget.title}',
                    ),
                  ),
                  const SizedBox(height: 10),
                  const Text('Citește pe telefon',
                      style: TextStyle(
                          color: TvColors.textSecondary,
                          fontSize: 12,
                          fontWeight: FontWeight.w600)),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _content() {
    final blocks = _blocks;
    if (blocks != null) {
      return ListView.builder(
        padding: const EdgeInsets.symmetric(vertical: 12),
        itemCount: blocks.length,
        itemBuilder: (context, i) => _Paragraph(
          block: blocks[i],
          focusNode: i == 0 ? _firstParagraph : null,
        ),
      );
    }
    if (_failed) {
      return const Text(
        'Nu am putut încărca textul. Scanează codul ca să-l citești pe '
        'telefon.',
        style: TextStyle(color: TvColors.textSecondary, fontSize: 14),
      );
    }
    return const Padding(
      padding: EdgeInsets.only(top: 40),
      child: Center(
        child: CircularProgressIndicator(
            color: TvColors.primary, strokeWidth: 2.5),
      ),
    );
  }
}

class _Paragraph extends StatelessWidget {
  const _Paragraph({required this.block, this.focusNode});

  final _LegalBlock block;
  final FocusNode? focusNode;

  @override
  Widget build(BuildContext context) {
    return TvFocusable(
      focusNode: focusNode,
      scrollIntoView: true,
      onSelect: () {},
      semanticLabel: block.text,
      builder: (context, focused, _) => Padding(
        padding: const EdgeInsets.only(bottom: 9),
        child: AnimatedDefaultTextStyle(
          duration: TvLook.focusChange,
          style: TextStyle(
            color: focused ? Colors.white : const Color(0x8CFFFFFF),
            fontSize: block.isHeading ? 17 : 14,
            fontWeight: block.isHeading ? FontWeight.w700 : FontWeight.w400,
            height: 1.45,
          ),
          child: Text(block.text),
        ),
      ),
    );
  }
}
