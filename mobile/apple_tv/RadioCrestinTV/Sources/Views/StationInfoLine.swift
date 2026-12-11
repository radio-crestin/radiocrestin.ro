import SwiftUI

/// A station's line over its song: its name, how many listen now and its
/// rating. "RVE SIBIU · 🎧 26 · ★★★★☆ (15)".
struct StationInfoLine: View {
    let station: Station
    var size: CGFloat = 21
    /// The stars: not on the resting screen.
    var showsRating = true
    /// The name as written, white and at this size, on the playing screens
    /// (the user: "i want the station name bigger, easier to see"); without
    /// it, in small grey capitals.
    var nameSize: CGFloat? = nil
    /// Off where the name stands elsewhere: the band's song line, without
    /// a song (`AmbientNowPlaying`).
    var showsName = true

    var body: some View {
        // A long name, large, keeps its words: the stars give way first,
        // then who listens ("Radio Philadelphia Melbourne" at 40 pt and its
        // stars overflowed the station page's lines).
        ViewThatFits(in: .horizontal) {
            items(showsListeners: true, showsRating: showsRating)
            items(showsListeners: true, showsRating: false)
            items(showsListeners: false, showsRating: false)
        }
        // Over the whole line: a count that gains a digit (99 to 100)
        // moves the stars, which then slide as it rolls.
        .animation(.easeInOut(duration: 0.25), value: station.totalListeners)
    }

    private func items(showsListeners: Bool, showsRating: Bool) -> some View {
        HStack(spacing: Theme.Spacing.md) {
            if showsName { name }
            if showsListeners, let listeners = station.totalListeners, listeners > 0 {
                HStack(spacing: 6) {
                    Image(systemName: "headphones")
                    // A new count rolls in place. With proportional digits
                    // 74 to 73 was narrower, and the stars after it moved.
                    Text("\(listeners)")
                        .monospacedDigit()
                        .contentTransition(.numericText(value: Double(listeners)))
                }
                .font(.system(size: size))
                .foregroundStyle(Theme.textSecondary)
                // One element: the icon alone read as "Audiobook".
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(
                    RomanianCount.phrase(listeners, one: "ascultător", many: "ascultători")
                )
            }
            if showsRating, station.averageRating > 0 {
                RatingStars(rating: station.averageRating, count: station.reviewCount, size: size)
            }
        }
    }

    @ViewBuilder
    private var name: some View {
        if let nameSize {
            Text(station.title)
                .font(.system(size: nameSize, weight: .bold))
                .foregroundStyle(Theme.textPrimary)
                .lineLimit(1)
        } else {
            Text(station.title.uppercased())
                .font(.system(size: size - 1, weight: .bold))
                .tracking(2)
                .foregroundStyle(Theme.textSecondary)
                .lineLimit(1)
        }
    }
}
