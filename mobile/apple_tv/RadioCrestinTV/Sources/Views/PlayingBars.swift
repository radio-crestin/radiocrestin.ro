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
