import SwiftUI

/// The idle screen, shown when the remote rests: the background picture
/// full screen, the clock in the top right corner, and what plays in the
/// bottom left one. The player shows it after its idle delay, the home
/// screen as its screensaver; any press brings the screen back.
struct AmbientView: View {
    /// What plays; none on the home screen's screensaver while nothing
    /// plays, which then shows the picture and the clock alone.
    let station: Station?
    @ObservedObject var player: AudioPlayer
    @ObservedObject var gallery: BackgroundGallery

    var body: some View {
        ZStack {
            Theme.background
            BackgroundPicture(gallery: gallery, fallback: station)
            legibilityShade
            VStack(alignment: .leading) {
                HStack(alignment: .top) {
                    Spacer()
                    AmbientClock()
                }
                Spacer()
                HStack(alignment: .bottom) {
                    if let station {
                        AmbientNowPlaying(station: station, player: player)
                    }
                    Spacer(minLength: Theme.Spacing.xxl)
                    PictureCredit(picture: gallery.current)
                }
            }
            .padding(.horizontal, 80)
            .padding(.vertical, 60)
        }
        .brandInCorner()
        .ignoresSafeArea()
        .accessibilityElement(children: .contain)
    }

    /// Darkens only the corners that carry text, so the picture shows.
    private var legibilityShade: some View {
        ZStack {
            LinearGradient(
                colors: [.clear, .clear, .black.opacity(0.75)],
                startPoint: .top, endPoint: .bottom
            )
            RadialGradient(
                colors: [.black.opacity(0.55), .clear],
                center: .topTrailing, startRadius: 0, endRadius: 700
            )
            // The brand's.
            RadialGradient(
                colors: [.black.opacity(0.45), .clear],
                center: .topLeading, startRadius: 0, endRadius: 600
            )
        }
        .accessibilityHidden(true)
    }
}

/// The background picture, fading slowly into the next; the station's
/// blurred artwork until the list of pictures loads.
struct BackgroundPicture: View {
    @ObservedObject var gallery: BackgroundGallery
    let fallback: Station?

    @Environment(\.displayScale) private var displayScale

    /// Wide enough for a 1080p screen; a 4K picture would push the station
    /// logos out of the shared image cache (64 MB).
    private static let pixels: CGFloat = 1920

    var body: some View {
        if let picture = gallery.current,
           let url = BackgroundGallery.url(of: picture, pixels: Self.pixels) {
            ArtworkImage(urls: [url], fade: .easeInOut(duration: 1.6))
        } else if let fallback {
            ArtworkImage(urls: StationArtwork.urls(
                for: fallback, width: 460, scale: displayScale
            ))
            .blur(radius: 60, opaque: true)
            .overlay(Color.black.opacity(0.5))
        } else {
            LinearGradient(
                colors: [Theme.primary.opacity(0.35), Theme.background],
                startPoint: .topLeading, endPoint: .bottomTrailing
            )
        }
    }
}

/// The time, large, and the day under it.
struct AmbientClock: View {
    private static let time: DateFormatter = formatter("HH:mm")
    private static let day: DateFormatter = formatter("EEEE, d MMMM")

    var body: some View {
        TimelineView(.everyMinute) { context in
            VStack(alignment: .trailing, spacing: 4) {
                Text(Self.time.string(from: context.date))
                    .font(.system(size: 88, weight: .semibold))
                    .monospacedDigit()
                    .foregroundStyle(.white)
                Text(Self.day.string(from: context.date).capitalizedFirst)
                    .font(.system(size: 26, weight: .medium))
                    .foregroundStyle(.white.opacity(0.8))
            }
            .shadow(color: .black.opacity(0.4), radius: 12)
        }
    }

    private static func formatter(_ format: String) -> DateFormatter {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "ro_RO")
        formatter.dateFormat = format
        return formatter
    }
}

/// What plays: its picture, the song (or the playlist's item), the artist
/// and the station. A station without a song names itself once, larger,
/// beside its picture.
private struct AmbientNowPlaying: View {
    let station: Station
    @ObservedObject var player: AudioPlayer

    private static let side: CGFloat = 220

    var body: some View {
        // The text stands on the picture's lower edge, as the whole block
        // stands in the screen's lower left corner.
        HStack(alignment: .bottom, spacing: Theme.Spacing.lg) {
            artwork
                .frame(width: Self.side, height: Self.side)
                .clipShape(RoundedRectangle(cornerRadius: 18))
                .shadow(color: .black.opacity(0.5), radius: 20, y: 8)
            Group {
                if namesOnlyTheStation {
                    stationAlone
                } else {
                    songAndStation
                }
            }
            .shadow(color: .black.opacity(0.4), radius: 10)
            .id(title + artist)
            .transition(.opacity)
        }
        .frame(maxWidth: 1100, alignment: .leading)
        .animation(.easeInOut(duration: 0.4), value: title + artist)
        .animation(.easeInOut(duration: 0.3), value: player.wantsToPlay)
    }

    private var songAndStation: some View {
        VStack(alignment: .leading, spacing: 8) {
            // The paused badge after the name: before it, it moved the name.
            HStack(spacing: Theme.Spacing.sm) {
                Text(station.title.uppercased())
                    .font(.system(size: 20, weight: .bold))
                    .tracking(2)
                    .foregroundStyle(.white.opacity(0.85))
                playbackSign(height: 20)
            }
            // One line: the block keeps its height from song to song.
            MarqueeText(text: title, font: .system(size: 44, weight: .heavy))
                .foregroundStyle(.white)
            if !artist.isEmpty {
                Text(artist)
                    .font(.system(size: 28))
                    .foregroundStyle(.white.opacity(0.85))
                    .lineLimit(1)
            }
        }
    }

    /// The station's name alone, on its picture's lower edge.
    private var stationAlone: some View {
        HStack(spacing: Theme.Spacing.md) {
            Text(station.title)
                .font(.system(size: 56, weight: .heavy))
                .foregroundStyle(.white)
                .lineLimit(1)
                .minimumScaleFactor(0.6)
            playbackSign(height: 30)
        }
    }

    /// "În pauză" while paused; nothing moves while it plays. Laid out all
    /// the time, hidden while it plays: shown and removed, it changed the
    /// line's height, which moved the title under it at every play or
    /// pause.
    private func playbackSign(height: CGFloat) -> some View {
        PausedBadge(size: height * 0.85)
            .opacity(player.wantsToPlay ? 0 : 1)
            .accessibilityHidden(player.wantsToPlay)
            .accessibilityLabel("În pauză")
    }

    /// No song, or a "song" that is the station's own name.
    private var namesOnlyTheStation: Bool {
        artist.isEmpty && title.caseInsensitiveCompare(station.title) == .orderedSame
    }

    private var title: String {
        if station.kind == .playlist, let item = player.currentPlaylistItem {
            return item.title
        }
        return station.songTitle.isEmpty ? station.title : station.songTitle
    }

    private var artist: String {
        station.kind == .playlist ? "" : station.songArtist
    }

    @ViewBuilder
    private var artwork: some View {
        if station.kind == .playlist,
           let thumb = player.currentPlaylistItem?.thumbnailUrl,
           let url = URL(string: thumb) {
            ArtworkImage(urls: [url])
                .background(Theme.surfaceVariant)
        } else {
            StationArtwork(
                station: station,
                cornerRadius: 18,
                targetSize: CGSize(width: Self.side, height: Self.side)
            )
        }
    }
}

/// The photographer's name, as the Unsplash License asks politely.
struct PictureCredit: View {
    let picture: BackgroundGallery.Picture?

    var body: some View {
        if let name = picture?.photographer, !name.isEmpty {
            Text("Foto: \(name) · Unsplash")
                .font(.system(size: 16, weight: .medium))
                .foregroundStyle(.white.opacity(0.6))
                .shadow(color: .black.opacity(0.5), radius: 6)
                .id(name)
                .transition(.opacity)
        }
    }
}

/// Shows `content` once the remote has rested `delay` seconds and
/// `condition` holds, until the next press or swipe, which only wakes the
/// screen (see `ActivityMonitor.swallowsNextInput`).
struct IdleOverlay<Content: View>: View {
    let delay: TimeInterval
    var isEnabled: Bool
    /// Checked when the delay is up, then every 15 s: the screensaver
    /// waits for something to play.
    var condition: () -> Bool
    /// The press or swipe that ended it, instead of only hiding it: the
    /// home screen's screensaver opens the player.
    var onWake: (() -> Void)?
    /// A change shows it at once: the player's screensaver button.
    var showRequest = 0
    @ViewBuilder let content: () -> Content

    @ObservedObject private var activity = ActivityMonitor.shared
    @State private var isShowing: Bool

    /// - Parameter startsShowing: shown at once, then faded out: the
    ///   player opened from the screensaver goes on from the same picture
    ///   and brings its controls in.
    init(
        delay: TimeInterval,
        isEnabled: Bool = true,
        startsShowing: Bool = false,
        showRequest: Int = 0,
        condition: @escaping () -> Bool = { true },
        onWake: (() -> Void)? = nil,
        @ViewBuilder content: @escaping () -> Content
    ) {
        self.delay = delay
        self.isEnabled = isEnabled
        self.condition = condition
        self.onWake = onWake
        self.content = content
        self.showRequest = showRequest
        _isShowing = State(initialValue: startsShowing)
    }

    private struct Wait: Equatable {
        let since: Date
        let delay: TimeInterval
        let isEnabled: Bool
    }

    var body: some View {
        ZStack {
            if isShowing {
                content().transition(.opacity)
                WakeCatcher()
            }
        }
        // Comes in slowly over the screen, goes at once on a press.
        .animation(
            isShowing ? .easeInOut(duration: 1.6) : .easeOut(duration: 0.5),
            value: isShowing
        )
        .task(id: Wait(since: activity.lastActivity, delay: delay,
                       isEnabled: isEnabled)) {
            await waitThenShow()
        }
        .onChange(of: activity.lastActivity) { _, _ in
            guard isShowing else { return }
            isShowing = false
            onWake?()
        }
        .onChange(of: isEnabled) { _, enabled in
            if !enabled { hide() }
        }
        .onChange(of: showRequest) { _, _ in
            guard isEnabled else { return }
            activity.swallowsNextInput = true
            isShowing = true
        }
        .onAppear(perform: fadeOutIfShown)
        .onDisappear(perform: hide)
    }

    /// Opened showing: the controls fade in once the screen is on.
    private func fadeOutIfShown() {
        guard isShowing else { return }
        Task { @MainActor in
            try? await Task.sleep(for: .milliseconds(250))
            isShowing = false
        }
    }

    private func waitThenShow() async {
        guard isEnabled, delay > 0 else { return }
        let left = activity.lastActivity.addingTimeInterval(delay)
            .timeIntervalSinceNow
        try? await Task.sleep(for: .seconds(max(0, left)))
        while !Task.isCancelled {
            if condition() {
                activity.swallowsNextInput = true
                isShowing = true
                return
            }
            try? await Task.sleep(for: .seconds(15))
        }
    }

    private func hide() {
        if isShowing { activity.swallowsNextInput = false }
        isShowing = false
    }
}

private extension String {
    /// "sâmbătă, 6 decembrie" → "Sâmbătă, 6 decembrie".
    var capitalizedFirst: String {
        prefix(1).uppercased() + dropFirst()
    }
}

/// Holds the focus while the screen rests, so that a swipe on the remote
/// (or in the iPhone's remote) lands on it and only wakes the screen. The
/// window's recognizer takes the presses (`RemoteActivityRecognizer`), but
/// a swipe moved the focus among the views behind the picture instead. It
/// fills the screen, so no view lies beyond it to move to: every move
/// comes to it.
struct WakeCatcher: View {
    @FocusState private var isFocused: Bool

    var body: some View {
        Color.clear
            .contentShape(Rectangle())
            .ignoresSafeArea()
            .focusable()
            .focused($isFocused)
            .onMoveCommand { _ in ActivityMonitor.shared.wake() }
            .onTapGesture { ActivityMonitor.shared.wake() }
            // Back only wakes the screen too: it closed the player, or
            // left the app from the home screen, with the picture still up.
            .onExitCommand { ActivityMonitor.shared.wake() }
            .accessibilityHidden(true)
            .task {
                // Once it is on screen the focus engine can give it the focus.
                try? await Task.sleep(for: .milliseconds(50))
                isFocused = true
            }
    }
}

/// The night modes over a screen (`NightModes`): dimmed in the night
/// hours; darker after a while without a press, which brightens it and
/// does nothing else; black once the sleep timer ran out, until a press.
/// Dark over the screen once the remote has rested for `delay`, gone at
/// the next press. Unlike `IdleOverlay`, the press that brightens the
/// screen also does what it does: the screen stays readable, not asleep.
private struct DimWhileResting: View {
    let opacity: Double
    let delay: TimeInterval

    @ObservedObject private var activity = ActivityMonitor.shared
    @State private var isResting = false

    var body: some View {
        Color.black.opacity(isResting ? opacity : 0)
            .ignoresSafeArea()
            .allowsHitTesting(false)
            .animation(
                isResting ? .easeInOut(duration: 1.6) : .easeOut(duration: 0.3),
                value: isResting
            )
            .task(id: activity.lastActivity) {
                isResting = false
                try? await Task.sleep(for: .seconds(delay))
                if !Task.isCancelled { isResting = true }
            }
    }
}

struct NightCurtain: View {
    @ObservedObject var modes: NightModes
    /// Off under a full-screen cover, which draws its own.
    var isEnabled = true

    @ObservedObject private var activity = ActivityMonitor.shared

    var body: some View {
        ZStack {
            // The night hours: dimmed while the remote rests, under the
            // rest; bright again at once while the listener moves around.
            if isEnabled, modes.isNightTime {
                DimWhileResting(opacity: modes.nightDim, delay: NightModes.nightDimDelay)
                    .transition(.opacity)
            }
            IdleOverlay(
                delay: NightModes.dimDelay,
                isEnabled: isEnabled && modes.dimsScreen && !modes.isAsleep
            ) {
                Color.black.opacity(0.8)
                    .ignoresSafeArea()
                    .allowsHitTesting(false)
            }
            if isEnabled, modes.isAsleep {
                Color.black.ignoresSafeArea()
                WakeCatcher()
            }
        }
        .animation(.easeInOut(duration: 1.2), value: modes.isAsleep)
        .animation(.easeInOut(duration: 2), value: modes.isNightTime)
        .animation(.easeInOut(duration: 0.4), value: modes.nightDim)
        .onChange(of: activity.lastActivity) { _, _ in
            if modes.isAsleep { modes.wake() }
        }
    }
}
