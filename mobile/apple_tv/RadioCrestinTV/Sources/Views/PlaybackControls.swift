import SwiftUI

// The pieces of playback the station page and the playing screen share:
// a playlist item's progress (`VodProgressBar`, `VodScrubber`), its times
// (`PlaybackTime`), a playlist's previous and next (`PlaylistStep`), and
// how long ago a song played (`SongAge`).

/// How long before the moment heard a song started, as "Melodii recente"
/// says it: "acum", "acum 5 min", then hours and days spelled out as on
/// Android TV — "acum 1 oră", "acum 3 ore", "acum 2 zile" — with "de"
/// from 20 on ("acum 20 de ore"). They read "2h" and "3z", and "z" is no
/// Romanian unit.
enum SongAge {
    static func phrase(startedAt start: Date, heardNow: Date) -> String {
        let minutes = Int(heardNow.timeIntervalSince(start)) / 60
        if minutes < 1 { return "acum" }
        if minutes < 60 { return "acum \(minutes) min" }
        let hours = minutes / 60
        if hours < 24 {
            return "acum "
                + RomanianCount.phrase(hours, one: "oră", many: "ore")
        }
        return "acum "
            + RomanianCount.phrase(hours / 24, one: "zi", many: "zile")
    }
}

// MARK: - VOD progress

/// Slim progress track with elapsed / total labels: a playlist item's,
/// in the station page's band (`VodScrubber`).
struct VodProgressBar: View {
    let position: Double
    let duration: Double
    /// In focus as a scrubber (`VodScrubber`): a large white dot at the
    /// position, in a soft glow of light; the track keeps its size.
    var isFocused = false
    /// The remote moves the head: its time rides under it, as in Apple's
    /// player, instead of standing at the start of the bar.
    var isScrubbing = false
    /// The times beside the bar, on its line, not under it: the station
    /// page's band keeps a radio's height. The time on the left follows
    /// the head while the remote moves it.
    var isInline = false

    private static let dotSide: CGFloat = 36
    private static let glowSide: CGFloat = 84
    /// Room the riding time keeps from the bar's ends and the length.
    private static let ridingLabelHalf: CGFloat = 44

    private var fraction: Double {
        guard duration > 0 else { return 0 }
        return min(1, max(0, position / duration))
    }

    var body: some View {
        if isInline { inline } else { stacked }
    }

    private var inline: some View {
        HStack(spacing: 18) {
            Text(PlaybackTime.format(position))
            track
            Text(duration > 0 ? PlaybackTime.format(duration) : "–:––")
        }
        .font(.system(size: 22, weight: .medium))
        .foregroundStyle(isFocused ? Theme.textPrimary : Theme.textSecondary)
        .monospacedDigit()
        .animation(.spring(response: 0.28, dampingFraction: 0.72), value: isFocused)
    }

    private var track: some View {
        GeometryReader { geo in
            ZStack(alignment: .leading) {
                Capsule().fill(Color.white.opacity(0.22))
                    .frame(height: Self.trackHeight)
                Capsule()
                    .fill(Theme.primary)
                    .frame(width: max(6, geo.size.width * fraction), height: Self.trackHeight)
                focusDot
                    .offset(x: geo.size.width * fraction - Self.glowSide / 2)
            }
            .frame(height: geo.size.height)
        }
        // The dot's box: nothing around the track moves when it shows.
        .frame(height: Self.dotSide)
    }

    private var stacked: some View {
        VStack(alignment: .leading, spacing: 4) {
            track
            HStack {
                Text(PlaybackTime.format(position))
                    .opacity(isScrubbing ? 0 : 1)
                Spacer()
                // Until the clip says how long it is.
                Text(duration > 0 ? PlaybackTime.format(duration) : "–:––")
                    .opacity(isScrubbing && fraction > 0.8 ? 0 : 1)
            }
            .overlay { if isScrubbing { ridingTime } }
            .font(.system(size: 18, weight: .medium))
            .foregroundStyle(isFocused ? Theme.textPrimary : Theme.textSecondary)
            .monospacedDigit()
        }
        .frame(maxWidth: 640)
        .animation(.spring(response: 0.28, dampingFraction: 0.72),
                   value: isFocused)
    }

    private static let trackHeight: CGFloat = 8

    /// The head's time, under the head, kept inside the bar.
    private var ridingTime: some View {
        GeometryReader { geo in
            let half = Self.ridingLabelHalf
            let x = min(max(half, geo.size.width * fraction), geo.size.width - half)
            Text(PlaybackTime.format(position))
                .foregroundStyle(Theme.textPrimary)
                .fixedSize()
                .position(x: x, y: geo.size.height / 2)
        }
    }

    /// The dot in focus, in a soft light around it that says the bar holds
    /// the focus, as tvOS lights what it focuses.
    private var focusDot: some View {
        ZStack {
            Circle()
                .fill(RadialGradient(
                    colors: [.white.opacity(0.45), .white.opacity(0)],
                    center: .center, startRadius: Self.dotSide / 2,
                    endRadius: Self.glowSide / 2
                ))
            Circle()
                .fill(.white)
                .frame(width: Self.dotSide, height: Self.dotSide)
                .shadow(color: .black.opacity(0.35), radius: 8, y: 2)
        }
        .frame(width: Self.glowSide, height: Self.glowSide)
        .scaleEffect(isFocused ? 1 : 0.2)
        .opacity(isFocused ? 1 : 0)
        .allowsHitTesting(false)
    }
}

/// The progress bar as a control, as in Apple's player: in focus, the
/// thumb sliding on the remote's touch surface moves the head with it (or
/// finely, circling) and lifting it seeks there; a click on the left or
/// right edge jumps 10 s, held it runs on; a press plays or pauses, or,
/// while the head moves, seeks there.
struct VodScrubber: View {
    let position: Double
    let duration: Double
    /// On one line, as tall as the station page's artist line
    /// (`VodProgressBar.isInline`).
    var isInline = false
    /// Where the clip goes once the remote lets go of the head.
    let onSeek: (Double) -> Void
    let onPress: () -> Void
    var onFocusChange: (Bool) -> Void = { _ in }
    /// The remote starts (true) or stops moving the head.
    var onScrubbingChange: (Bool) -> Void = { _ in }
    /// The head moved while the remote holds it: a paused video shows the
    /// frame there.
    var onPreview: (Double) -> Void = { _ in }

    static let step: Double = HoldScrub.jump

    @FocusState private var isFocused: Bool
    @State private var scrub = ScrubState()

    var body: some View {
        VodProgressBar(
            position: scrub.target ?? position,
            duration: duration,
            isFocused: isFocused,
            isScrubbing: scrub.isScrubbing,
            isInline: isInline
        )
        .focusable()
        .focused($isFocused)
        .background(
            RemoteScrubbing(isActive: isFocused && duration > 0, onInput: apply)
        )
        .onTapGesture(perform: pressed)
        .onChange(of: isFocused) { _, focused in
            if !focused { seek(to: scrub.commit()) }
            onFocusChange(focused)
        }
        .onChange(of: scrub.isScrubbing) { _, scrubbing in onScrubbingChange(scrubbing) }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Poziția în clip")
        .accessibilityValue(
            "\(PlaybackTime.format(position)) din \(PlaybackTime.format(duration))"
        )
        .accessibilityAdjustableAction { direction in
            switch direction {
            case .increment: seek(to: position + Self.step)
            case .decrement: seek(to: position - Self.step)
            @unknown default: break
            }
        }
    }

    private func apply(_ input: RemoteScrubInput) {
        if let seekTo = scrub.apply(input, position: position, duration: duration) {
            seek(to: seekTo)
        } else if let target = scrub.target {
            onPreview(target)
        }
    }

    /// A click on the touch surface while the head moves seeks there, as
    /// in Apple's player; otherwise it plays or pauses.
    private func pressed() {
        if scrub.isScrubbing {
            seek(to: scrub.commit())
        } else {
            onPress()
        }
    }

    private func seek(to seconds: Double?) {
        // Nothing to seek until the clip says how long it is.
        guard let seconds, duration > 0 else { return }
        onSeek(min(max(0, seconds), duration))
    }
}

/// Formats a duration in seconds as `m:ss` (or `h:mm:ss` past an hour).
enum PlaybackTime {
    static func format(_ seconds: Double) -> String {
        guard seconds.isFinite, seconds >= 0 else { return "0:00" }
        let total = Int(seconds.rounded())
        let hours = total / 3600
        let minutes = (total % 3600) / 60
        let secs = total % 60
        if hours > 0 {
            return String(format: "%d:%02d:%02d", hours, minutes, secs)
        }
        return String(format: "%d:%02d", minutes, secs)
    }
}

/// The on-screen previous and next of a playlist, as the remote's (see
/// `PlaybackCoordinator`): its items, and past either end the station
/// before or after.
@MainActor
enum PlaylistStep {
    static func next(_ player: AudioPlayer, orStation nextStation: () -> Void) {
        if player.playlistCount > 0, !player.isOnLastPlaylistItem {
            player.nextItem()
        } else {
            nextStation()
        }
    }

    static func previous(_ player: AudioPlayer, orStation previousStation: () -> Void) {
        if player.playlistCount > 0, !player.isOnFirstPlaylistItem {
            player.previousItem()
        } else {
            previousStation()
        }
    }
}
