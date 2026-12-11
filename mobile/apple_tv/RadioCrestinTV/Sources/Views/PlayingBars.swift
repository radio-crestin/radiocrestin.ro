import SwiftUI

/// Bars that move like a level meter while the audio plays and rest low
/// while it is paused or connecting, as Apple Music marks what plays.
///
/// They follow a rhythm of their own, not the sound: tvOS gives an app no
/// levels of a stream it plays (AVPlayer has no audio tap for HLS). Each
/// bar mixes a quick beat with a slow swell at its own pace, so together
/// they never repeat in an obvious way. One sign, playing or not: the
/// bars only settle, so a station that connects and then plays does not
/// flicker between two symbols.
struct PlayingBars: View {
    let isPlaying: Bool
    var height: CGFloat = 22
    var color: Color = Theme.primaryBright

    private static let barCount = 4

    var body: some View {
        TimelineView(.animation(minimumInterval: 1 / 30, paused: !isPlaying)) {
            context in
            let time = context.date.timeIntervalSinceReferenceDate
            HStack(alignment: .bottom, spacing: height * 0.14) {
                ForEach(0..<Self.barCount, id: \.self) { bar in
                    Capsule()
                        .fill(color)
                        .frame(
                            width: height * 0.17,
                            height: height * level(of: bar, at: time)
                        )
                }
            }
            .frame(height: height, alignment: .bottom)
        }
        .animation(.easeInOut(duration: 0.35), value: isPlaying)
        .accessibilityHidden(true)
    }

    /// The bar's height, a share of the full one.
    private func level(of bar: Int, at time: TimeInterval) -> CGFloat {
        guard isPlaying else { return Self.resting[bar] }
        let phase = Double(bar) * 1.9
        let beat = 0.5 + 0.5 * sin(time * (6.1 + Double(bar) * 1.7) + phase)
        let swell = 0.5 + 0.5 * sin(time * (0.9 + Double(bar) * 0.23) + phase)
        let flutter = 0.5 + 0.5 * sin(time * 13.3 + phase * 2.3)
        let mix = 0.55 * beat + 0.3 * swell + 0.15 * flutter
        return CGFloat(0.2 + 0.8 * mix)
    }

    /// Low and uneven, so resting bars still read as a level meter.
    private static let resting: [CGFloat] = [0.3, 0.5, 0.22, 0.38]
}

/// "În pauză" in a frosted capsule with the pause glyph, in the system's
/// own look: where the audio stopped, as the system's Now Playing says it.
struct PausedBadge: View {
    var size: CGFloat = 18

    var body: some View {
        HStack(spacing: size * 0.4) {
            Image(systemName: "pause.fill")
                .font(.system(size: size * 0.8, weight: .bold))
            Text("În pauză")
                .font(.system(size: size, weight: .semibold))
        }
        .foregroundStyle(.white)
        .padding(.horizontal, size * 0.75)
        .padding(.vertical, size * 0.35)
        .background(.ultraThinMaterial, in: Capsule())
        .overlay(Capsule().stroke(.white.opacity(0.18), lineWidth: 1))
        .environment(\.colorScheme, .dark)
    }
}

/// Beside a station's name on the playing screens: a spinner while its
/// audio or video loads (the user: "while the video or audio streaming is
/// loading, display a loading indicator near the station title"), "În
/// pauză" while paused, nothing while it plays. Laid out all the time at
/// the badge's size, shown or not: the name before it and the line around
/// it never move.
struct PlaybackSign: View {
    let shown: Shown
    /// The badge's text size.
    var size: CGFloat = 18

    enum Shown: Equatable { case none, loading, paused }

    var body: some View {
        // The badge keeps the room, shown or not. Loading shows on the song's
        // lines instead (`LoadingSkeleton`); a spinner turned here.
        PausedBadge(size: size)
            .opacity(shown == .paused ? 1 : 0)
            .animation(.easeInOut(duration: 0.15), value: shown)
            .accessibilityElement(children: .ignore)
            .accessibilityHidden(shown != .paused)
            .accessibilityLabel("În pauză")
    }

    /// Loading wins while it connects; a station that can't play here (a
    /// playlist of YouTube clips) is not paused, it never played.
    static func shown(isConnecting: Bool, wantsToPlay: Bool, canPlay: Bool) -> Shown {
        if isConnecting { return .loading }
        return wantsToPlay || !canPlay ? .none : .paused
    }
}

extension PlaybackSign.Shown {
    /// The sign of `station`, which `player` plays.
    @MainActor
    static func of(_ station: Station, player: AudioPlayer) -> Self {
        PlaybackSign.shown(isConnecting: player.isConnecting,
                           wantsToPlay: player.wantsToPlay,
                           canPlay: !station.hasOnlyUnplayableItems)
    }
}

/// While a station loads, its song's lines as a light skeleton: they dim and
/// brighten softly, and a blank line shows a soft bar in its place
/// (`SkeletonLine`). Nothing for a load shorter than `grace`, then it rises
/// slowly: a quick load shows nothing, a longer one fades in (the user: "the
/// loading animation should be a slight skeleton for the metadata, if it's
/// less than 1s don't even display it, or display progresivvely"). It took
/// the place of a spinner beside the station's name.
struct LoadingSkeleton: ViewModifier {
    let isLoading: Bool
    /// A blank line's bar: hidden until the skeleton shows.
    var appears = false

    @State private var shownSince: Date?

    /// A load this short shows nothing.
    static let grace: Duration = .milliseconds(700)
    /// From nothing to the skeleton's full strength.
    static let rise: TimeInterval = 1.0
    /// One breath: dimmer, then bright again.
    static let period: TimeInterval = 1.6

    func body(content: Content) -> some View {
        TimelineView(.animation(minimumInterval: 1 / 30, paused: shownSince == nil)) { timeline in
            content.opacity(Self.opacity(at: timeline.date, since: shownSince, appears: appears))
        }
        .animation(.easeOut(duration: 0.3), value: shownSince == nil)
        .task(id: isLoading) {
            guard isLoading else {
                shownSince = nil
                return
            }
            try? await Task.sleep(for: Self.grace)
            guard !Task.isCancelled else { return }
            shownSince = Date()
        }
    }

    /// A line's opacity: 1 at rest, breathing between 0.8 and 0.45 once the
    /// skeleton has risen; a bar's: 0 at rest, between 1 and 0.55.
    static func opacity(at date: Date, since: Date?, appears: Bool) -> Double {
        guard let since else { return appears ? 0 : 1 }
        let elapsed = max(0, date.timeIntervalSince(since))
        let strength = min(1, elapsed / rise)
        let breath = (1 - cos(2 * .pi * elapsed / period)) / 2
        return appears
            ? strength * (1 - 0.45 * breath)
            : 1 - strength * (0.2 + 0.35 * breath)
    }
}

extension View {
    /// The song's lines while what plays loads (`LoadingSkeleton`).
    func loadingSkeleton(_ isLoading: Bool, appears: Bool = false) -> some View {
        modifier(LoadingSkeleton(isLoading: isLoading, appears: appears))
    }
}

/// A line of the song (its title, its artist) in the skeleton: blank while
/// what plays loads, a soft bar of `bar`'s size stands in its place.
struct SkeletonLine<Line: View>: View {
    let isBlank: Bool
    let isLoading: Bool
    let bar: CGSize
    @ViewBuilder let line: () -> Line

    var body: some View {
        ZStack(alignment: .leading) {
            // While it loads, the bar alone: the line comes once the
            // station plays (the user: "don't display them until it's
            // played"), fading in.
            if isBlank || isLoading {
                RoundedRectangle(cornerRadius: bar.height / 2, style: .continuous)
                    .fill(.white.opacity(0.16))
                    .frame(width: bar.width, height: bar.height)
                    .loadingSkeleton(isLoading, appears: true)
                    .accessibilityHidden(true)
            }
            line()
                .opacity(isLoading ? 0 : 1)
                .animation(.easeOut(duration: 0.3), value: isLoading)
        }
    }
}
