import SwiftUI

/// Where the resting screen's corners stand.
enum AmbientLayout {
    /// From the screen's sides: tvOS's safe area.
    static let sideInset: CGFloat = 80
    /// Under what plays, in the lower left corner: the side's inset times
    /// the golden ratio. At the safe area's 60 pt the block sat on the
    /// screen's edge.
    static let bottomInset: CGFloat = (sideInset * 1.618).rounded()
}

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
            .padding(.horizontal, AmbientLayout.sideInset)
            .padding(.top, 60)
            .padding(.bottom, AmbientLayout.bottomInset)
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
struct AmbientNowPlaying: View {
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
            // As on the player: its name, who listens, its rating.
            HStack(spacing: Theme.Spacing.sm) {
                StationInfoLine(station: station, size: 21, showsRating: false)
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

    /// The station's name alone, in the middle of its picture's height:
    /// on the lower edge, a single line looked dropped.
    private var stationAlone: some View {
        HStack(spacing: Theme.Spacing.md) {
            Text(station.title)
                .font(.system(size: 56, weight: .heavy))
                .foregroundStyle(.white)
                .lineLimit(1)
                .minimumScaleFactor(0.6)
            playbackSign(height: 30)
        }
        .frame(height: Self.side)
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
    /// Told of the press or swipe that ends it, once that is up and before
    /// it goes: the screen under it gives the focus back to where it was
    /// (see `finishWaking`).
    var onWake: (() -> Void)?
    /// A change shows it at once: the screensaver button, Back.
    var showRequest = 0
    /// A change shows it sooner, until the next press: a station just
    /// tuned in (see `RestDelay`).
    var restSoonRequest = 0
    /// Back on it is the system's, which leaves the app (the home screen's
    /// resting screen), instead of waking the screen.
    var backLeaves = false
    /// A video plays: it rests into the video sooner (`RestDelay`).
    var isVideo = false
    /// Shows after `RestDelay.onPlayer` while the main screen's focus is
    /// on the player (`PlayerFocus`).
    var restsSoonOnPlayer = false
    @ViewBuilder let content: () -> Content

    @ObservedObject private var activity = ActivityMonitor.shared
    @ObservedObject private var playerFocus = PlayerFocus.shared
    @Environment(\.scenePhase) private var scenePhase
    @State private var isShowing: Bool
    /// Woken: it goes once the waking press is up and the focus is back.
    @State private var isWaking = false
    /// The wake waiting for its press to be up.
    @State private var pendingWake: UUID?
    /// Shows sooner (`restSoonRequest`), until the next press.
    @State private var restsSoon = false

    /// - Parameter startsShowing: shown at once, then faded out: the
    ///   player opened from the screensaver goes on from the same picture
    ///   and brings its controls in.
    init(
        delay: TimeInterval,
        isEnabled: Bool = true,
        startsShowing: Bool = false,
        showRequest: Int = 0,
        restSoonRequest: Int = 0,
        backLeaves: Bool = false,
        restsSoonOnPlayer: Bool = false,
        isVideo: Bool = false,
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
        self.restSoonRequest = restSoonRequest
        self.backLeaves = backLeaves
        self.restsSoonOnPlayer = restsSoonOnPlayer
        self.isVideo = isVideo
        _isShowing = State(initialValue: startsShowing)
    }

    private struct Wait: Equatable {
        let since: Date
        let delay: TimeInterval
        let isEnabled: Bool
    }

    private var currentDelay: TimeInterval {
        RestDelay.current(delay: delay, afterTuneIn: restsSoon,
                          onPlayer: restsSoonOnPlayer && playerFocus.isOnPlayer,
                          isVideo: isVideo)
    }

    var body: some View {
        ZStack {
            if isShowing {
                content().transition(.opacity)
                WakeCatcher(backLeaves: backLeaves)
            }
        }
        // Comes in slowly over the screen, goes softly on a press.
        .animation(
            isShowing ? .easeInOut(duration: 2.4) : .easeInOut(duration: 1.0),
            value: isShowing
        )
        .task(id: Wait(since: activity.lastActivity, delay: currentDelay,
                       isEnabled: isEnabled)) {
            await waitThenShow()
        }
        .onChange(of: activity.lastActivity) { _, _ in
            restsSoon = false
            guard isShowing, !isWaking else { return }
            wake()
        }
        .onChange(of: activity.isWakingInputDown) { _, isDown in
            if !isDown, let pendingWake { finishWaking(pendingWake) }
        }
        .onChange(of: isEnabled) { _, enabled in
            if !enabled { hide() }
        }
        .onChange(of: showRequest) { _, _ in
            guard isEnabled else { return }
            show()
        }
        .onChange(of: restSoonRequest) { _, _ in
            restsSoon = true
        }
        .onChange(of: scenePhase) { _, phase in
            // Out of the app, the resting screen and the verse go at once:
            // back in, the app shows itself, and the wait starts again
            // from that moment (`RootView.handleScenePhase` notes it). The
            // user: "all the time the app is opened, even from the
            // background, hide the daily Bible verse … when getting out of
            // the app reset it too".
            if phase == .background { hideAtOnce() }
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
        let delay = currentDelay
        guard isEnabled, delay > 0 else { return }
        let left = activity.lastActivity.addingTimeInterval(delay)
            .timeIntervalSinceNow
        try? await Task.sleep(for: .seconds(max(0, left)))
        while !Task.isCancelled {
            if condition() {
                show()
                return
            }
            try? await Task.sleep(for: .seconds(15))
        }
    }

    private func show() {
        activity.swallowsNextInput = true
        if backLeaves { activity.backLeavesRest = true }
        isWaking = false
        isShowing = true
    }

    /// A press or swipe: without `onWake` it goes at once; with it, once
    /// the press is up (`finishWaking`).
    private func wake() {
        guard onWake != nil else {
            hide()
            return
        }
        isWaking = true
        let wake = UUID()
        pendingWake = wake
        guard activity.isWakingInputDown else {
            finishWaking(wake)
            return
        }
        Task { @MainActor in
            // Should the press's end be missed, the screen still comes back.
            try? await Task.sleep(for: .seconds(1))
            finishWaking(wake)
        }
    }

    /// The screen under it gives the focus back first (`onWake`), then it
    /// goes. Gone first, it took its focus catcher (`WakeCatcher`) away
    /// with the focus, which tvOS then gave to a card of the first row:
    /// the page scrolled up, and a button that held the focus before lost
    /// it. Both wait for the waking press to be up: the focus moved while
    /// it was down took it, and the button it landed on acted on it.
    private func finishWaking(_ wake: UUID) {
        guard pendingWake == wake else { return }
        pendingWake = nil
        onWake?()
        Task { @MainActor in
            try? await Task.sleep(for: Self.refocusTime)
            hide()
        }
    }

    /// Long enough for a focus request to go down to its card.
    private static var refocusTime: Duration { .milliseconds(150) }

    /// Gone without its fade, while nobody looks.
    private func hideAtOnce() {
        var still = Transaction()
        still.disablesAnimations = true
        withTransaction(still) { hide() }
    }

    private func hide() {
        if isShowing {
            activity.swallowsNextInput = false
            activity.swallowsUntil = Date().addingTimeInterval(0.5)
            if backLeaves { activity.backLeavesRest = false }
        }
        isWaking = false
        pendingWake = nil
        isShowing = false
    }
}

/// How long the remote rests before the resting screen shows.
enum RestDelay {
    /// After a station is tuned in from a card, and on the player's
    /// buttons: a minute, not sooner (the user: "display the screensaver in
    /// 60s and not that fast"); the listener's own delay when shorter.
    static let afterTuneIn: TimeInterval = 60
    /// While the focus rests on the player's buttons: the station plays
    /// and nothing else is being looked at.
    static let onPlayer: TimeInterval = 60

    /// A video's page rests into the video alone sooner, as its player
    /// hides its controls (`VideoControls`): 3 s after a tune-in, 5 s
    /// after a press on its buttons.
    static let videoAfterTuneIn: TimeInterval = 3
    static let videoOnPlayer: TimeInterval = 5

    /// The listener's delay, shorter after a tune-in or on the player.
    /// None when the listener turned the screensaver off.
    static func current(
        delay: TimeInterval,
        afterTuneIn: Bool,
        onPlayer: Bool = false,
        isVideo: Bool = false
    ) -> TimeInterval {
        guard delay > 0 else { return delay }
        if isVideo, afterTuneIn { return min(delay, Self.videoAfterTuneIn) }
        if isVideo, onPlayer { return min(delay, Self.videoOnPlayer) }
        if onPlayer { return min(delay, Self.onPlayer) }
        return afterTuneIn ? min(delay, Self.afterTuneIn) : delay
    }
}

/// Whether the main screen's focus is on the player's buttons (not the
/// corner, not the rows): the screensaver then comes after
/// `RestDelay.onPlayer`.
@MainActor
final class PlayerFocus: ObservableObject {
    static let shared = PlayerFocus()

    @Published private(set) var isOnPlayer = false

    func set(_ onPlayer: Bool) {
        if isOnPlayer != onPlayer { isOnPlayer = onPlayer }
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
    /// Back is the system's: it leaves the app (the home screen's resting
    /// screen, see `ActivityMonitor.backLeavesRest`).
    var backLeaves = false

    @FocusState private var isFocused: Bool

    var body: some View {
        Color.clear
            .contentShape(Rectangle())
            .ignoresSafeArea()
            .focusable()
            .focused($isFocused)
            .onMoveCommand { _ in ActivityMonitor.shared.wake() }
            .onTapGesture { ActivityMonitor.shared.wake() }
            // Back only wakes the screen too, over the player: it closed
            // the player with the picture still up.
            .onExitCommand(perform: backLeaves ? nil : { ActivityMonitor.shared.wake() })
            .accessibilityHidden(true)
            .task {
                // Once it is on screen the focus engine can give it the focus.
                try? await Task.sleep(for: .milliseconds(50))
                isFocused = true
            }
    }
}

/// The sleep timer over a screen (`NightModes`): black once it ran out,
/// until a press. The night hours dim only the resting screens
/// (`nightDimmed`); there is no other darkening.
struct NightCurtain: View {
    @ObservedObject var modes: NightModes
    /// Off under a full-screen cover, which draws its own.
    var isEnabled = true

    @ObservedObject private var activity = ActivityMonitor.shared

    var body: some View {
        ZStack {
            // The night hours dim only the resting screens (`nightDimmed`).
            if isEnabled, modes.isAsleep {
                Color.black.ignoresSafeArea()
                WakeCatcher()
            }
        }
        .animation(.easeInOut(duration: 1.2), value: modes.isAsleep)
        .onChange(of: activity.lastActivity) { _, _ in
            if modes.isAsleep { modes.wake() }
        }
    }
}
