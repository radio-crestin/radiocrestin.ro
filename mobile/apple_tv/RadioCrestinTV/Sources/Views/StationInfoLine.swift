import SwiftUI

/// A station's line over its song: its name, how many listen now and its
/// rating. "RVE SIBIU · 🎧 26 · ★★★★☆ (15)".
struct StationInfoLine: View {
    let station: Station
    var size: CGFloat = 21
    /// The stars: not on the resting screen.
    var showsRating = true

    var body: some View {
        HStack(spacing: Theme.Spacing.md) {
            Text(station.title.uppercased())
                .font(.system(size: size - 1, weight: .bold))
                .tracking(2)
                .foregroundStyle(Theme.textSecondary)
                .lineLimit(1)
            if let listeners = station.totalListeners, listeners > 0 {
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
        // Over the whole line: a count that gains a digit (99 to 100)
        // moves the stars, which then slide as it rolls.
        .animation(.easeInOut(duration: 0.25), value: station.totalListeners)
    }
}
