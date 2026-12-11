import SwiftUI

/// Where the resting screen's corners stand.
enum AmbientLayout {
    /// From the screen's sides: tvOS's safe area.
    static let sideInset: CGFloat = 80
    /// Under what plays and the picture's credit, in the lower corners: as
    /// far from the bottom as from the sides, as the brand stands from the
    /// top (the user: "move on the screensaver the credit and the metadata
    /// station a bit lower"; the golden ratio's 129 pt sat high).
    static let bottomInset: CGFloat = sideInset
    static let screenHeight: CGFloat = 1080

    // The band at the bottom, as on a TV (`AmbientNowPlaying`): the
    // picture, then the station's line, the song, large, its artist, and
    // the row the station page's buttons stand in, empty while the screen
    // rests: the lines stay in place as the buttons come and go.
    static let labelSize: CGFloat = 24
    static let titleSize: CGFloat = 56
    static let artistSize: CGFloat = 30
    static let labelHeight = lineHeight(labelSize, .bold)
    static let titleHeight = lineHeight(titleSize, .heavy)
    static let artistHeight = lineHeight(artistSize, .regular)
    static let lineGap: CGFloat = 4
    static let textHeight = labelHeight + lineGap + titleHeight + lineGap + artistHeight
    /// Between the artist and the buttons.
    static let controlsGap: CGFloat = 28
    /// The buttons' row: the play button's height.
    static let controlsHeight: CGFloat = 88
    /// A playlist item's scrubber (`VodProgressBar`): its dot's box, then
    /// the times under it; over the buttons.
    static let scrubberHeight: CGFloat = 36 + 4 + 22
    static let scrubberGap: CGFloat = 16

    /// Under the lines, the buttons' room: a playlist's has its scrubber's.
    static func controlsRoom(hasScrubber: Bool) -> CGFloat {
        controlsGap + controlsHeight + (hasScrubber ? scrubberGap + scrubberHeight : 0)
    }

    /// The picture: as tall as the lines and the buttons' room.
    static let artworkSide = textHeight + controlsRoom(hasScrubber: false)
    static let artworkGap: CGFloat = Theme.Spacing.xl
    /// From the screen's left edge to the lines and the buttons.
    static let textLeading = sideInset + artworkSide + artworkGap
    /// From the top of the screen to the buttons.
    static let controlsTop = screenHeight - bottomInset - controlsHeight
    /// From the top of the screen to a playlist item's scrubber.
    static let scrubberTop = controlsTop - scrubberGap - scrubberHeight
    /// From the top of the screen to the artist's line.
    static func artistTop(hasScrubber: Bool) -> CGFloat {
        screenHeight - bottomInset - controlsRoom(hasScrubber: hasScrubber) - artistHeight
    }

    private static func lineHeight(_ size: CGFloat, _ weight: UIFont.Weight) -> CGFloat {
        UIFont.systemFont(ofSize: size, weight: weight).lineHeight.rounded(.up)
    }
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
    /// The song's lyrics above it, or a notice that it has some
    /// (`AmbientLyrics`); none where the screen shows no lyrics.
    var lyrics: AmbientLyricsSource? = nil
    /// Under the station page's controls (`HomeChrome`), which bring the
    /// brand, the corner's buttons and the play button: no clock, brand or
    /// "În pauză" of its own. Otherwise the same screen, so resting only
    /// takes the buttons away (the user: "remove the radio page view and
    /// integrate in this section to the bottom.. like it's on a normal tv").
    var isStationPage = false
    /// The page rests (`StationPageRest`): the clock shows, and "În pauză".
    var isResting = false
    /// A video plays behind it: no picture of its own.
    var showsPicture = true

    @ObservedObject private var fire = Fireplace.shared

    var body: some View {
        ZStack {
            if showsPicture {
                Theme.background
                // While the fireplace burns, the fire alone: no picture
                // under it to show through as the screen fades in (the
                // user: "the animation is not going through the unsplash
                // image but use directly the fireplace").
                if !fire.isShowing {
                    BackgroundPicture(gallery: gallery, fallback: station)
                }
                // Part of this screen as it fades in, not faded in on its
                // own over it.
                FireplaceBackdrop(fadesIn: false)
            }
            legibilityShade
            VStack(alignment: .leading) {
                HStack(alignment: .top) {
                    Spacer()
                    // Its room kept: the lines under it stay in place.
                    AmbientClock()
                        .opacity(isStationPage && !isResting ? 0 : 1)
                }
                // The lyrics over the room above the band, out of the
                // layout: however tall, they never push the band (a
                // playlist's, with its scrubber's room, pushed the whole
                // screen 54 pt past its edge, and the page's buttons off
                // their row).
                Spacer(minLength: 0)
                    .overlay(alignment: .bottomLeading) { lyricsBlock }
                HStack(alignment: .bottom) {
                    if let station {
                        // The song takes the row up to the credit, which
                        // keeps its whole width.
                        AmbientNowPlaying(station: station, player: player,
                                          showsLyricsNotice: showsLyricsNotice,
                                          isStationPage: isStationPage && !isResting)
                            .layoutPriority(1)
                    }
                    Spacer(minLength: Theme.Spacing.xxl)
                    BackdropCredit(picture: gallery.current)
                        .fixedSize()
                }
            }
            .padding(.horizontal, AmbientLayout.sideInset)
            .padding(.top, 60)
            .padding(.bottom, AmbientLayout.bottomInset)
        }
        .modifier(BrandUnlessPage(isStationPage: isStationPage))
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

    private static let pixels = BackgroundGallery.screenPixels

    var body: some View {
        if let picture = gallery.current,
           let url = BackgroundGallery.url(of: picture, pixels: Self.pixels) {
            ArtworkImage(urls: [url], fade: .easeInOut(duration: 1.6))
        } else if let fallback {
            ArtworkImage(
                urls: StationArtwork.urls(for: fallback, width: 460, scale: displayScale),
                standIns: StationArtwork.standIns(for: fallback, scale: displayScale),
                station: fallback.id
            )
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

/// The brand in the top left corner, except under the station page's
/// controls, which draw it in the same place.
private struct BrandUnlessPage: ViewModifier {
    let isStationPage: Bool

    func body(content: Content) -> some View {
        if isStationPage { content } else { content.brandInCorner() }
    }
}

/// What plays, as a TV's band at the bottom (the user: "integrate in this
/// section to the bottom.. like it's on a normal tv"): its picture, then the
/// station's line in small capitals with who listens, the song, largest, its
/// artist, and the room of the station page's buttons (`HomeChrome`), empty
/// while the screen rests. The song leads, the station names where it plays
/// (the user: "the text structure and priority is not good"); without a
/// song, the station's name takes the song's line, said once. Every line
/// keeps its room: nothing moves when a song comes or goes.
struct AmbientNowPlaying: View {
    let station: Station
    @ObservedObject var player: AudioPlayer
    /// "Melodia are versuri" over the lines (`AmbientLyricsNotice`).
    var showsLyricsNotice = false
    /// Under the station page's controls: no "În pauză" (its play button
    /// says it), and a playlist's line is the page's button, which opens
    /// its items.
    var isStationPage = false

    var body: some View {
        HStack(alignment: .bottom, spacing: AmbientLayout.artworkGap) {
            NowPlayingArtwork(station: station, player: player,
                              side: AmbientLayout.artworkSide, cornerRadius: 20)
                .shadow(color: .black.opacity(0.5), radius: 20, y: 8)
            VStack(alignment: .leading, spacing: AmbientLayout.lineGap) {
                if showsLyricsNotice {
                    AmbientLyricsNotice()
                        .padding(.bottom, 10)
                }
                stationLine
                    .frame(height: AmbientLayout.labelHeight, alignment: .leading)
                song
                Color.clear
                    .frame(height: AmbientLayout.controlsRoom(hasScrubber: station.kind == .playlist)
                           - AmbientLayout.lineGap)
            }
            .shadow(color: .black.opacity(0.45), radius: 10)
        }
        // As wide as its row lets it: a long song name reads further
        // before it ends in "…" and slides.
        .frame(maxWidth: .infinity, alignment: .leading)
        // Another station shows whole in one frame; its song fades.
        .cutsOnStationChange(station.id)
    }

    /// The song's lines, each in its room. Another song fades in over the
    /// last in place.
    private var song: some View {
        ZStack(alignment: .bottomLeading) {
            songLines(title: title, artist: artist)
                .id(title + artist)
                .transition(.opacity)
        }
        .animation(.easeInOut(duration: 0.4), value: title + artist)
    }

    /// The song, largest, over its artist. One line each: too long, a line
    /// ends in "…" and now and then slides to its end; the artist's later,
    /// so the two don't move together.
    private func songLines(title: String, artist: String) -> some View {
        VStack(alignment: .leading, spacing: AmbientLayout.lineGap) {
            SkeletonLine(isBlank: title.isEmpty, isLoading: isLoading,
                         bar: CGSize(width: 380, height: 34)) {
                MarqueeText(text: title.isEmpty ? " " : title,
                            font: .system(size: AmbientLayout.titleSize, weight: .heavy),
                            truncatesAtRest: true)
                    .foregroundStyle(.white)
                    .accessibilityHidden(title.isEmpty)
            }
            .frame(height: AmbientLayout.titleHeight, alignment: .leading)
            SkeletonLine(isBlank: artist.isEmpty, isLoading: isLoading,
                         bar: CGSize(width: 220, height: 20)) {
                MarqueeText(text: artist.isEmpty ? " " : artist,
                            font: .system(size: AmbientLayout.artistSize),
                            startDelay: .seconds(6), truncatesAtRest: true)
                    .foregroundStyle(.white.opacity(0.8))
                    .accessibilityHidden(artist.isEmpty)
            }
            .frame(height: AmbientLayout.artistHeight, alignment: .leading)
        }
    }

    /// The station's name in small capitals, who listens, and whether it
    /// is paused; without a song, the name stands on the song's line.
    ///
    /// One line, laid out once: `StationInfoLine` chooses among three
    /// (`ViewThatFits`), for rows narrower than the band, and choosing took
    /// 16 of a station change's 43 ms on the simulator.
    private var stationLine: some View {
        HStack(spacing: Theme.Spacing.md) {
            if hasSong {
                Text(station.title.uppercased())
                    .font(.system(size: AmbientLayout.labelSize - 1, weight: .bold))
                    .tracking(2)
                    .foregroundStyle(Theme.textSecondary)
                    .lineLimit(1)
                    .layoutPriority(1)
            }
            if let listeners = station.totalListeners, listeners > 0 {
                ListenerCount(count: listeners, size: AmbientLayout.labelSize)
                    .animation(.easeInOut(duration: 0.25), value: listeners)
            }
            if !isStationPage {
                PlaybackSign(shown: .of(station, player: player), size: 18)
            }
        }
    }

    private var songTitle: String { NowPlayingLines.song(station, player: player) }

    private var hasSong: Bool { !songTitle.isEmpty }

    /// The song, or the station's name without one.
    private var title: String { hasSong ? songTitle : station.title }

    /// The artist; on the station page, a playlist's line is its button.
    private var artist: String {
        isStationPage && station.kind == .playlist ? "" : NowPlayingLines.artist(station)
    }

    private var isLoading: Bool { PlaybackSign.Shown.of(station, player: player) == .loading }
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
    /// Shows after `RestDelay.soon` while the main screen's focus is on
    /// the player (`PlayerFocus`).
    var restsSoonOnPlayer = false
    /// Told when it starts to rest, and when it wakes or goes: in the same
    /// update, so the screen under it changes in the same frame.
    var onRest: ((Bool) -> Void)?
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
    /// Woken at once (`ActivityMonitor.wakeAtOnce`): the content is gone,
    /// its focus catcher stays until the focus is back.
    @State private var contentIsCut = false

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
        condition: @escaping () -> Bool = { true },
        onWake: (() -> Void)? = nil,
        onRest: ((Bool) -> Void)? = nil,
        @ViewBuilder content: @escaping () -> Content
    ) {
        self.onRest = onRest
        self.delay = delay
        self.isEnabled = isEnabled
        self.condition = condition
        self.onWake = onWake
        self.content = content
        self.showRequest = showRequest
        self.restSoonRequest = restSoonRequest
        self.backLeaves = backLeaves
        self.restsSoonOnPlayer = restsSoonOnPlayer
        _isShowing = State(initialValue: startsShowing)
    }

    private struct Wait: Equatable {
        let since: Date
        let delay: TimeInterval
        let isEnabled: Bool
        /// Out of the app, nothing counts down.
        let isInFront: Bool
    }

    private var currentDelay: TimeInterval {
        RestDelay.current(delay: delay, afterTuneIn: restsSoon,
                          onPlayer: restsSoonOnPlayer && playerFocus.isOnPlayer)
    }

    var body: some View {
        ZStack {
            if isShowing {
                if !contentIsCut {
                    content().transition(.opacity)
                }
                WakeCatcher(backLeaves: backLeaves)
            }
        }
        // Comes as a cut (the user: "the transition to screen saver should
        // be a cut"; it faded in over 2.4 s), goes softly on a press.
        .animation(isShowing ? nil : .easeInOut(duration: 1.0), value: isShowing)
        .task(id: Wait(since: activity.lastActivity, delay: currentDelay,
                       isEnabled: isEnabled, isInFront: scenePhase == .active)) {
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
            // Out of the app, the resting screen and the verse go at once,
            // already as the app leaves the front (Home, Control Center),
            // before tvOS keeps its picture of the app to show on the way
            // back, and they never come while it is away: back in, the app
            // shows itself, and the wait starts again from that moment
            // (`RootView.handleScenePhase` notes it). The user: "when i get
            // inside the app always i want to see the normal app"; a paused
            // station's verse, come while the app was away, showed on the
            // way back.
            if phase != .active { hideAtOnce() }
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
        guard isEnabled, delay > 0, scenePhase == .active else { return }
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
        onRest?(true)
    }

    /// A press or swipe: without `onWake` it goes at once; with it, once
    /// the press is up (`finishWaking`).
    private func wake() {
        onRest?(false)
        if activity.wakesAtOnce { cutContent() }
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

    /// The content gone in the next frame, without its fade: the screen
    /// under it shows at once.
    private func cutContent() {
        withTransaction(StationChange.transaction) { contentIsCut = true }
    }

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
        contentIsCut = false
        onRest?(false)
    }
}

/// How long the remote rests before the resting screen shows.
enum RestDelay {
    /// After a station is tuned in from a card, and on the player's
    /// buttons, a radio's or a video's: 3 s without a press (the user:
    /// "reduce the display of the screensaver to be faster at 3s"; 5 s for
    /// a radio before); the listener's own delay when shorter. The corner,
    /// its menu and the rows keep the listener's delay.
    static let soon: TimeInterval = 3

    /// The listener's delay, shorter after a tune-in or on the player.
    /// None when the listener turned the screensaver off.
    static func current(
        delay: TimeInterval,
        afterTuneIn: Bool,
        onPlayer: Bool = false
    ) -> TimeInterval {
        guard delay > 0 else { return delay }
        return afterTuneIn || onPlayer ? min(delay, soon) : delay
    }
}

/// The station page is its own resting screen: the playing screen with the
/// page's buttons in its band (the user: "like it's on a normal tv"). When
/// the home screen rests over it, the resting screen draws nothing of its
/// own: the page's buttons go and its clock comes (`HomeChrome`,
/// `AmbientView`), and nothing is built or taken down. A press back on the
/// page, previous / next too, then shows in the next frame, with no second
/// playing screen to update and remove.
@MainActor
final class StationPageRest: ObservableObject {
    static let shared = StationPageRest()

    /// The station page shows, over the list.
    @Published private(set) var isPageShown = false
    /// The home screen rests, not waking.
    @Published private(set) var isResting = false

    /// The page rests: its buttons are gone, its clock shows.
    var restsOnPage: Bool { isPageShown && isResting }

    func pageShown(_ shown: Bool) {
        if isPageShown != shown { isPageShown = shown }
    }

    func resting(_ resting: Bool) {
        if isResting != resting { isResting = resting }
    }
}

/// Whether the main screen's focus is on the player's buttons (not the
/// corner, not the rows): the screensaver then comes after
/// `RestDelay.soon`.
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
