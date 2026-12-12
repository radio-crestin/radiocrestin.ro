import 'package:flutter/material.dart';
import 'package:radio_crestin/services/station_reviews_service.dart';
import 'package:radio_crestin/theme.dart';
import 'package:radio_crestin/tv/tv_platform.dart';
import 'package:radio_crestin/types/station_review.dart';
import 'package:radio_crestin/utils/romanian_count.dart';
import 'package:radio_crestin/utils/romanian_months.dart';

/// The words of the reviews list; the reply's heading is the reviews
/// contract's, as on radiocrestin.ro.
abstract final class StationReviewsCopy {
  static const title = 'Recenzii';
  static const replyHeading = 'Răspunsul postului';
  static const empty = 'Încă nu sunt recenzii';
  static const emptyHint = 'Aici vei vedea ce scriu ascultătorii despre acest post.';
  static const failed = 'Nu am putut încărca recenziile.';
  static const failedHint = 'Verifică conexiunea la internet și încearcă din nou.';
  static const retry = 'Încearcă din nou';

  /// "4.8 · 564 de recenzii".
  static String summary(double rating, int count) =>
      '${rating.toStringAsFixed(1).replaceFirst('.', ',')} · '
      '${romanianCount(count, one: 'recenzie', many: 'recenzii')}';
}

/// A station's reviews, newest first, each with the station's reply under
/// it, a page at a time as the list scrolls; in a sheet on the phone, in a
/// dialog on the computer (see `showDesktopStationReviews`).
class StationReviewsModal extends StatefulWidget {
  const StationReviewsModal({
    super.key,
    required this.stationId,
    required this.stationTitle,
    required this.averageRating,
    required this.reviewCount,
    this.service,
  });

  final int stationId;
  final String stationTitle;

  /// The station's rating and how many reviews it has, for the summary;
  /// none shows with 0.
  final double averageRating;
  final int reviewCount;

  /// Reads the pages; a fresh one when null.
  final StationReviewsService? service;

  /// Opens the list in a sheet over the app.
  static Future<void> show(
    BuildContext context, {
    required int stationId,
    required String stationTitle,
    required double averageRating,
    required int reviewCount,
  }) {
    return showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      backgroundColor: Colors.transparent,
      // Named so PostHog records a `$screen` for it.
      routeSettings: const RouteSettings(name: '/station-reviews'),
      builder: (context) => StationReviewsModal(
        stationId: stationId,
        stationTitle: stationTitle,
        averageRating: averageRating,
        reviewCount: reviewCount,
      ),
    );
  }

  @override
  State<StationReviewsModal> createState() => _StationReviewsModalState();
}

class _StationReviewsModalState extends State<StationReviewsModal> {
  late final _service = widget.service ?? StationReviewsService();
  final _scrollController = ScrollController();
  final _reviews = <StationReview>[];
  bool _loading = false;
  bool _failed = false;
  bool _hasMore = true;

  /// How close to the end of the list the next page is asked for.
  static const _prefetchExtent = 600.0;

  @override
  void initState() {
    super.initState();
    _scrollController.addListener(_loadMoreNearEnd);
    _loadMore();
  }

  @override
  void dispose() {
    _scrollController.dispose();
    super.dispose();
  }

  void _loadMoreNearEnd() {
    if (_failed || !_scrollController.hasClients) return;
    if (_scrollController.position.extentAfter < _prefetchExtent) {
      _loadMore();
    }
  }

  Future<void> _loadMore() async {
    if (_loading || !_hasMore) return;
    setState(() {
      _loading = true;
      _failed = false;
    });
    try {
      final page = await _service.fetchPage(
        stationId: widget.stationId,
        offset: _reviews.length,
      );
      if (!mounted) return;
      final known = {for (final review in _reviews) review.id};
      final fresh = [
        for (final review in page.reviews)
          if (known.add(review.id)) review,
      ];
      setState(() {
        _reviews.addAll(fresh);
        // A page with nothing new ends the list, whatever the API says.
        _hasMore = page.hasMore && fresh.isNotEmpty;
        _loading = false;
      });
      // A first page shorter than the screen leaves nothing to scroll to.
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) _loadMoreNearEnd();
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _failed = true;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    return Container(
      decoration: BoxDecoration(
        color: isDark ? AppColors.darkSurface : AppColors.lightSurface,
        borderRadius: TvPlatform.isDesktop
            ? null
            : const BorderRadius.vertical(top: Radius.circular(20)),
      ),
      child: Column(
        children: [
          _Header(
            stationTitle: widget.stationTitle,
            averageRating: widget.averageRating,
            reviewCount: widget.reviewCount,
          ),
          Expanded(child: _buildBody()),
        ],
      ),
    );
  }

  Widget _buildBody() {
    if (_reviews.isEmpty) {
      if (_failed) {
        return _Notice(
          icon: Icons.cloud_off_rounded,
          title: StationReviewsCopy.failed,
          hint: StationReviewsCopy.failedHint,
          onRetry: _loadMore,
        );
      }
      if (!_hasMore) {
        return const _Notice(
          icon: Icons.star_outline_rounded,
          title: StationReviewsCopy.empty,
          hint: StationReviewsCopy.emptyHint,
        );
      }
      return const Center(child: _Spinner());
    }
    return ListView.separated(
      key: const ValueKey('station-reviews-list'),
      controller: _scrollController,
      // The sheet runs under the home indicator / navigation bar.
      padding: EdgeInsets.fromLTRB(
        16,
        8,
        16,
        24 + MediaQuery.paddingOf(context).bottom,
      ),
      itemCount: _reviews.length + 1,
      separatorBuilder: (_, __) => const SizedBox(height: 10),
      itemBuilder: (context, index) => index < _reviews.length
          ? _ReviewTile(review: _reviews[index])
          : _ListEnd(
              loading: _loading,
              failed: _failed,
              onRetry: _loadMore,
            ),
    );
  }
}

/// The drag handle, "Recenzii", the station's name, its rating and the
/// close button.
class _Header extends StatelessWidget {
  const _Header({
    required this.stationTitle,
    required this.averageRating,
    required this.reviewCount,
  });

  final String stationTitle;
  final double averageRating;
  final int reviewCount;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        // The computer shows the list in a dialog, not a sheet.
        if (TvPlatform.isDesktop)
          const SizedBox(height: 16)
        else
          Container(
            width: 36,
            height: 4,
            margin: const EdgeInsets.only(top: 10, bottom: 6),
            decoration: BoxDecoration(
              color: isDark ? Colors.white24 : Colors.black12,
              borderRadius: BorderRadius.circular(2),
            ),
          ),
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 4, 8, 8),
          child: Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      StationReviewsCopy.title,
                      style: theme.textTheme.titleLarge?.copyWith(
                        fontWeight: FontWeight.w700,
                        fontSize: 20,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      stationTitle,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        fontSize: 14,
                        color: theme.textSecondary,
                      ),
                    ),
                    if (averageRating > 0 && reviewCount > 0) ...[
                      const SizedBox(height: 6),
                      _Summary(rating: averageRating, count: reviewCount),
                    ],
                  ],
                ),
              ),
              IconButton(
                tooltip: 'Închide',
                icon: Icon(
                  Icons.close,
                  size: 22,
                  color: theme.colorScheme.onSurfaceVariant,
                ),
                onPressed: () => Navigator.of(context).pop(),
              ),
            ],
          ),
        ),
      ],
    );
  }
}

/// "★ 4.8 · 564 de recenzii".
class _Summary extends StatelessWidget {
  const _Summary({required this.rating, required this.count});

  final double rating;
  final int count;

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        const Icon(Icons.star_rounded, size: 16, color: AppColors.rating),
        const SizedBox(width: 4),
        Flexible(
          child: Text(
            StationReviewsCopy.summary(rating, count),
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(
              fontSize: 13,
              fontWeight: FontWeight.w600,
              color: Theme.of(context).textSecondary,
            ),
          ),
        ),
      ],
    );
  }
}

/// One review: its stars and date, what the listener wrote, and the
/// station's reply under it.
class _ReviewTile extends StatelessWidget {
  const _ReviewTile({required this.review});

  final StationReview review;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final isDark = theme.brightness == Brightness.dark;
    final reply = review.reply;
    return Container(
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 14),
      decoration: BoxDecoration(
        color: isDark
            ? Colors.white.withValues(alpha: 0.05)
            : Colors.black.withValues(alpha: 0.035),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              _Stars(stars: review.stars),
              const Spacer(),
              Text(
                reviewDate(review.createdAt),
                style: TextStyle(fontSize: 12, color: theme.textSecondary),
              ),
            ],
          ),
          if (review.message.isNotEmpty) ...[
            const SizedBox(height: 8),
            Text(
              review.message,
              style: TextStyle(
                fontSize: 14.5,
                height: 1.45,
                color: theme.colorScheme.onSurface,
              ),
            ),
          ],
          if (reply != null) _StationReply(text: reply, at: review.replyAt),
        ],
      ),
    );
  }
}

/// "8 decembrie 2026", in the phone's time zone.
String reviewDate(DateTime time) =>
    '${time.day} ${romanianMonths[time.month - 1]} ${time.year}';

/// The station's reply, indented behind a quiet rule in smaller, quieter
/// type, so the listener's review stays the main text of the card.
class _StationReply extends StatelessWidget {
  const _StationReply({required this.text, required this.at});

  final String text;
  final DateTime? at;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final quiet = theme.textSecondary;
    final at = this.at;
    return Container(
      margin: const EdgeInsets.only(top: 10),
      padding: const EdgeInsets.only(left: 12, top: 2, bottom: 2),
      decoration: BoxDecoration(
        border: Border(
          left: BorderSide(
            color: theme.colorScheme.onSurface.withValues(alpha: 0.22),
            width: 2,
          ),
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Wrap(
            spacing: 8,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text(
                StationReviewsCopy.replyHeading,
                style: TextStyle(
                  fontSize: 12.5,
                  fontWeight: FontWeight.w600,
                  color: theme.colorScheme.onSurface,
                ),
              ),
              if (at != null)
                Text(
                  reviewDate(at),
                  style: TextStyle(fontSize: 12, color: quiet),
                ),
            ],
          ),
          const SizedBox(height: 4),
          // Plain text: line breaks kept, nothing in it read as markup.
          Text(
            text,
            style: TextStyle(fontSize: 13.5, height: 1.45, color: quiet),
          ),
        ],
      ),
    );
  }
}

/// Five stars, [stars] of them filled; read as "4 din 5 stele".
class _Stars extends StatelessWidget {
  const _Stars({required this.stars});

  final int stars;

  @override
  Widget build(BuildContext context) {
    final empty = Theme.of(context).colorScheme.onSurface.withValues(
          alpha: 0.25,
        );
    return Semantics(
      label: '$stars din 5 stele',
      child: ExcludeSemantics(
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            for (var i = 1; i <= 5; i++)
              Icon(
                Icons.star_rounded,
                size: 16,
                color: i <= stars ? AppColors.rating : empty,
              ),
          ],
        ),
      ),
    );
  }
}

/// Under the last review: a spinner while the next page loads, or a way to
/// ask again when it failed.
class _ListEnd extends StatelessWidget {
  const _ListEnd({
    required this.loading,
    required this.failed,
    required this.onRetry,
  });

  final bool loading;
  final bool failed;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    if (loading) {
      return const Padding(
        padding: EdgeInsets.symmetric(vertical: 16),
        child: Center(child: _Spinner()),
      );
    }
    if (!failed) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: Column(
        children: [
          Text(
            StationReviewsCopy.failed,
            textAlign: TextAlign.center,
            style: TextStyle(
              fontSize: 13,
              color: Theme.of(context).textSecondary,
            ),
          ),
          TextButton(
            onPressed: onRetry,
            child: const Text(StationReviewsCopy.retry),
          ),
        ],
      ),
    );
  }
}

/// The list's place when it has nothing to show: no reviews yet, or the
/// first page failed (with [onRetry]).
class _Notice extends StatelessWidget {
  const _Notice({
    required this.icon,
    required this.title,
    required this.hint,
    this.onRetry,
  });

  final IconData icon;
  final String title;
  final String hint;
  final VoidCallback? onRetry;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final onRetry = this.onRetry;
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.symmetric(horizontal: 40, vertical: 32),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(
              icon,
              size: 44,
              color: theme.colorScheme.onSurfaceVariant.withValues(alpha: 0.4),
            ),
            const SizedBox(height: 14),
            Text(
              title,
              textAlign: TextAlign.center,
              style: theme.textTheme.titleMedium?.copyWith(
                fontWeight: FontWeight.w600,
              ),
            ),
            const SizedBox(height: 6),
            Text(
              hint,
              textAlign: TextAlign.center,
              style: TextStyle(
                fontSize: 14,
                height: 1.4,
                color: theme.textSecondary,
              ),
            ),
            if (onRetry != null) ...[
              const SizedBox(height: 16),
              FilledButton(
                onPressed: onRetry,
                // The app's filled-button pink: white keeps 4.5:1 on it.
                style: FilledButton.styleFrom(
                  backgroundColor: AppColors.deviceAction,
                  foregroundColor: Colors.white,
                ),
                child: const Text(StationReviewsCopy.retry),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _Spinner extends StatelessWidget {
  const _Spinner();

  @override
  Widget build(BuildContext context) {
    return const SizedBox.square(
      dimension: 24,
      child: CircularProgressIndicator(
        strokeWidth: 2.5,
        color: AppColors.primary,
      ),
    );
  }
}
