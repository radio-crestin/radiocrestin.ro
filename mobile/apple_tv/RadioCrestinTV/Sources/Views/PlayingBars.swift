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
    /// Off on a page whose play button already says it (the user: "in the
    /// station page, don't display In pauza, because we already have the
    /// pause button"): only the spinner, in its own room.
    var showsPaused = true

    enum Shown: Equatable { case none, loading, paused }

    var body: some View {
        ZStack(alignment: .leading) {
            // The badge keeps the room, shown or not.
            if showsPaused {
                PausedBadge(size: size)
                    .opacity(shown == .paused ? 1 : 0)
            } else {
                Color.clear.frame(width: size * 1.5, height: size * 1.5)
            }
            // Turning only while it shows. The system's spinner came out
            // small and grey beside the name.
            if shown == .loading {
                Spinner(side: size * 1.5)
                    .transition(.opacity)
            }
        }
        .animation(.easeInOut(duration: 0.15), value: shown)
        .accessibilityElement(children: .ignore)
        .accessibilityHidden(shown == .none || (shown == .paused && !showsPaused))
        .accessibilityLabel(shown == .loading ? "Se încarcă" : "În pauză")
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

/// A white arc turning, the size of a line of text.
private struct Spinner: View {
    let side: CGFloat

    @State private var isTurning = false

    var body: some View {
        Circle()
            .trim(from: 0.15, to: 1)
            .stroke(.white, style: StrokeStyle(lineWidth: side * 0.14, lineCap: .round))
            .frame(width: side, height: side)
            .rotationEffect(.degrees(isTurning ? 360 : 0))
            .animation(.linear(duration: 0.9).repeatForever(autoreverses: false),
                       value: isTurning)
            .onAppear { isTurning = true }
    }
}
