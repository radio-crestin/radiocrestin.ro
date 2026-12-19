import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:posthog_flutter/posthog_flutter.dart' show PostHogMaskWidget;
import 'package:radio_crestin/theme.dart';

/// The reviewer's optional email, in the reviews API contract's words, the
/// same as on radiocrestin.ro.
abstract final class ReviewEmailCopy {
  static const label = 'E-mail (opțional)';
  static const hint =
      'Îți scriem doar dacă postul îți răspunde. Nu îți publicăm adresa.';
  // The API's own words (`INVALID_EMAIL_MESSAGE`), so both say the same.
  static const invalid =
      'Adresa de e-mail nu pare corectă. Verific-o sau lasă câmpul gol.';
}

/// Same limit as the API (`SubmitReviewInput.email`).
const reviewEmailMaxLength = 254;

final _emailShape = RegExp(r'^[^\s@]+@[^\s@]+\.[^\s@]+$');

/// The error to show under the email, or null when it can be sent: empty is
/// fine. The API checks it again and answers a 400 for what this lets through.
String? reviewEmailError(String value) {
  final email = value.trim();
  if (email.isEmpty) return null;
  final valid =
      email.length <= reviewEmailMaxLength && _emailShape.hasMatch(email);
  return valid ? null : ReviewEmailCopy.invalid;
}

/// Label, hint and field for the reviewer's optional email, with [error]
/// under the field.
class ReviewEmailField extends StatelessWidget {
  const ReviewEmailField({
    super.key,
    required this.controller,
    required this.focusNode,
    required this.onChanged,
    this.error,
    this.enabled = true,
  });

  final TextEditingController controller;
  final FocusNode focusNode;
  final ValueChanged<String> onChanged;
  final String? error;
  final bool enabled;

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final quiet = isDark ? Colors.white60 : Colors.black54;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          ReviewEmailCopy.label,
          style: TextStyle(
            fontSize: 13,
            fontWeight: FontWeight.w600,
            color: quiet,
          ),
        ),
        const SizedBox(height: 2),
        Text(
          ReviewEmailCopy.hint,
          style: TextStyle(
            fontSize: 12,
            color: isDark ? Colors.white38 : Colors.black45,
          ),
        ),
        const SizedBox(height: 8),
        // An address is personal data: session replay never shows it.
        PostHogMaskWidget(
          child: _EmailInput(
            controller: controller,
            focusNode: focusNode,
            onChanged: onChanged,
            error: error,
            enabled: enabled,
          ),
        ),
      ],
    );
  }
}

class _EmailInput extends StatelessWidget {
  const _EmailInput({
    required this.controller,
    required this.focusNode,
    required this.onChanged,
    required this.error,
    required this.enabled,
  });

  final TextEditingController controller;
  final FocusNode focusNode;
  final ValueChanged<String> onChanged;
  final String? error;
  final bool enabled;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final border = isDark ? Colors.white10 : Colors.black12;
    final errorColor = isDark ? AppColors.errorOnDark : AppColors.error;
    OutlineInputBorder outline(Color color, [double width = 1]) =>
        OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: BorderSide(color: color, width: width),
        );
    return TextField(
      key: const ValueKey('review-email'),
      controller: controller,
      focusNode: focusNode,
      onChanged: onChanged,
      enabled: enabled,
      keyboardType: TextInputType.emailAddress,
      autofillHints: const [AutofillHints.email],
      autocorrect: false,
      enableSuggestions: false,
      textCapitalization: TextCapitalization.none,
      textInputAction: TextInputAction.done,
      inputFormatters: [
        LengthLimitingTextInputFormatter(reviewEmailMaxLength),
      ],
      style: TextStyle(fontSize: 14, color: theme.colorScheme.onSurface),
      decoration: InputDecoration(
        isDense: true,
        errorText: error,
        errorMaxLines: 2,
        errorStyle: TextStyle(fontSize: 12, color: errorColor),
        filled: true,
        fillColor: isDark
            ? Colors.white.withValues(alpha: 0.05)
            : Colors.black.withValues(alpha: 0.03),
        border: outline(border),
        enabledBorder: outline(border),
        disabledBorder: outline(border),
        focusedBorder: outline(AppColors.primary, 1.5),
        errorBorder: outline(errorColor),
        focusedErrorBorder: outline(errorColor, 1.5),
        contentPadding: const EdgeInsets.symmetric(
          horizontal: 14,
          vertical: 14,
        ),
      ),
    );
  }
}
