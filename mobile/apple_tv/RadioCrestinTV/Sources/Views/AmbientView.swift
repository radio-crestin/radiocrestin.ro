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
    /// The station's name over the song, white: seen at a glance, all the
    /// time (it was 23 pt grey small capitals).
    static let labelSize: CGFloat = 32
    /// Its listeners beside it, and its row and place while the band leads
    /// with the station (`StationAnnouncement`).
    static let detailSize: CGFloat = 24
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

    /// Under the lines, the buttons' room, a playlist's too: its item's
    /// progress stands in the artist's line (`VodProgressBar.isInline`).
    static let controlsRoom = controlsGap + controlsHeight

    /// The picture: as tall as the lines and the buttons' room.
    static let artworkSide = textHeight + controlsRoom
    /// Under the lines without the buttons: they stand in the middle of
    /// the picture's height.
    static let centringRoom = ((artworkSide - textHeight) / 2).rounded()
    static let artworkGap: CGFloat = Theme.Spacing.xl
    /// The station's logo in the corner of its song's picture, as radio
    /// apps put it on a show's: about a third of the picture.
    static let badgeSide: CGFloat = (artworkSide / 3).rounded()
    static let badgeInset: CGFloat = 12
    static let badgeCornerRadius: CGFloat = 16
    /// From the screen's left edge to the lines and the buttons.
    static let textLeading = sideInset + artworkSide + artworkGap
    /// From the top of the screen to the buttons.
    static let controlsTop = screenHeight - bottomInset - controlsHeight
    /// From the top of the screen to the artist's line.
    static let artistTop = screenHeight - bottomInset - controlsRoom - artistHeight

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

    @ObservedObject private var fire = Fireplace.shared

    var body: some View {
        ZStack {
            Theme.background
            // While the fireplace burns, the fire alone: no picture under it
            // to show through as the screen fades in (the user: "the
            // animation is not going through the unsplash image but use
            // directly the fireplace").
            if !fire.isShowing {
                BackgroundPicture(gallery: gallery, fallback: station)
            }
            // Part of this screen as it fades in, not faded in on its own
            // over it.
            FireplaceBackdrop(fadesIn: false)
            AmbientShade()
            VStack(alignment: .leading) {
                HStack(alignment: .top) {
                    Spacer()
                    AmbientClock()
                }
                // The lyrics over the room above the band, out of the
                // layout: however tall, they never push the band.
                Spacer(minLength: 0)
                    .overlay(alignment: .bottomLeading) { bandLyrics.block }
                HStack(alignment: .bottom) {
                    if let station {
                        // The song takes the row up to the credit, which
                        // keeps its whole width.
                        AmbientNowPlaying(station: station, player: player,
                                          showsLyricsNotice: bandLyrics.showsNotice)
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
        .brandInCorner()
        .ignoresSafeArea()
        .accessibilityElement(children: .contain)
    }

    private var bandLyrics: BandLyrics {
        BandLyrics(station: station, player: player, source: lyrics)
    }
}

/// Darkens only the corners that carry text, so the picture shows.
struct AmbientShade: View {
    var body: some View {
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

/// What plays, as a TV's band at the bottom (the user: "integrate in this
/// section to the bottom.. like it's on a normal tv"): its picture, then the
/// station's name, white, with who listens, the song, largest, its artist,
/// and the room of the station page's buttons (`HomeChrome`), empty while
/// the screen rests. The song leads, the station names where it plays (the
/// user: "the text structure and priority is not good"); without a song,
/// the station's name takes the song's line too. Every line keeps its
/// room: nothing moves when a song comes or goes.
///
/// The station shows all the time: its logo stands in the corner of its
/// song's picture, and its name is the second line in size. After previous
/// / next the band leads with the new station for a few seconds
/// (`StationAnnouncement`): its logo is the picture, its name takes the
/// song's line, its row and place stand over it, and the song is under it;
/// then the song leads again, in place (the user chose "station first, then
/// the song" to see the station playing "much easier … especially when
/// switching channels").
struct AmbientNowPlaying: View {
    let station: Station
    @ObservedObject var player: AudioPlayer
    /// "Melodia are versuri" over the lines (`AmbientLyricsNotice`).
    var showsLyricsNotice = false
    /// Under the station page's controls: no "În pauză" (its play button
    /// says it), and a playlist item's progress in the artist's line.
    var isStationPage = false
    /// The playing screen's: the picture turns into the verse pane's logo
    /// (`PlayerScreen`).
    var glass: Namespace.ID? = nil
    /// The home screen's rows, which name the station's place while the
    /// band leads with it; without them, the place's line stays empty.
    var shelves: [StationShelf] = []

    @ObservedObject private var announcement = StationAnnouncement.shared

    var body: some View {
        HStack(alignment: .bottom, spacing: AmbientLayout.artworkGap) {
            NowPlayingArtwork(station: station, player: player,
                              side: AmbientLayout.artworkSide, cornerRadius: 20,
                              showsLogo: leadsWithStation)
                .overlay(alignment: .bottomTrailing) { logoBadge }
                .matchedGlass(.artwork, in: glass)
                .shadow(color: .black.opacity(0.5), radius: 20, y: 8)
            VStack(alignment: .leading, spacing: AmbientLayout.lineGap) {
                lines
                Color.clear
                    .frame(height: roomUnder - AmbientLayout.lineGap)
            }
            .offset(y: centringShift)
            // A song's artist coming or going; a state's change moves it
            // as the screen moves.
            .animation(.easeInOut(duration: 0.4), value: hasNoArtist)
            .shadow(color: .black.opacity(0.45), radius: 10)
        }
        // As wide as its row lets it: a long song name reads further
        // before it ends in "…" and slides.
        .frame(maxWidth: .infinity, alignment: .leading)
        // Another station shows whole in one frame, leading with its name
        // after previous / next; its song fades.
        .cutsOnStationChange(station.id)
    }

    /// After previous / next, for a few seconds (`StationAnnouncement`).
    private var leadsWithStation: Bool { announcement.stationId == station.id }

    /// The station's line and the song's, moving as one as the screen
    /// moves (`geometryGroup`): SwiftUI moves each line on its own, and a
    /// song fading in while the band rose stood where the band would end,
    /// the last where it was, over the other lines for a moment.
    private var lines: some View {
        VStack(alignment: .leading, spacing: AmbientLayout.lineGap) {
            if showsLyricsNotice {
                AmbientLyricsNotice()
                    .padding(.bottom, 10)
            }
            topLine
                .frame(height: AmbientLayout.labelHeight, alignment: .leading)
            song
        }
        .geometryGroup()
    }

    /// The song's lines, each in its room. Another song fades in over the
    /// last in place, as the song does taking the lead back from the
    /// station's name.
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
    /// so the two don't move together. Shown as soon as the API names them,
    /// also while the station's audio loads (the user: "display the
    /// metadata things directly, even when the station audio was not
    /// loaded").
    private func songLines(title: String, artist: String) -> some View {
        VStack(alignment: .leading, spacing: AmbientLayout.lineGap) {
            MarqueeText(text: title.isEmpty ? " " : title,
                        font: .system(size: AmbientLayout.titleSize, weight: .heavy),
                        truncatesAtRest: true)
                .foregroundStyle(.white)
                .accessibilityHidden(title.isEmpty)
                .frame(height: AmbientLayout.titleHeight, alignment: .leading)
            MarqueeText(text: artist.isEmpty ? " " : artist,
                        font: .system(size: AmbientLayout.artistSize),
                        startDelay: .seconds(6), truncatesAtRest: true)
                .foregroundStyle(.white.opacity(0.8))
                .accessibilityHidden(artist.isEmpty)
                .frame(height: AmbientLayout.artistHeight, alignment: .leading)
        }
    }

    /// Over the song: the station's line; while the band leads with the
    /// station, its row and place, the name being the line under it.
    private var topLine: some View {
        ZStack(alignment: .leading) {
            if leadsWithStation {
                placeLine
                    .transition(.opacity)
            } else {
                stationLine
                    .transition(.opacity)
            }
        }
    }

    /// The station's name, white, who listens, and whether it is paused.
    /// Also without a song, when the name stands on the song's line too
    /// (the user: "radio micul samaritean should also display the station
    /// name").
    ///
    /// One line, laid out once: `StationInfoLine` chooses among three
    /// (`ViewThatFits`), for rows narrower than the band, and choosing took
    /// 16 of a station change's 43 ms on the simulator.
    private var stationLine: some View {
        HStack(spacing: Theme.Spacing.md) {
            Text(station.title)
                .font(.system(size: AmbientLayout.labelSize, weight: .bold))
                .foregroundStyle(.white)
                .lineLimit(1)
                .layoutPriority(1)
            if let listeners = station.totalListeners, listeners > 0 {
                ListenerCount(count: listeners, size: AmbientLayout.detailSize)
                    .animation(.easeInOut(duration: 0.25), value: listeners)
            }
            if !isStationPage {
                PlaybackSign(shown: .of(station, player: player), size: 18)
            }
        }
    }

    /// The station's row on the home screen and its place there, in small
    /// capitals: "FAVORITE · 3 DIN 3".
    @ViewBuilder
    private var placeLine: some View {
        if let place = shelves.place(of: station.id) {
            Text(place.uppercased())
                .font(.system(size: AmbientLayout.detailSize, weight: .bold))
                .tracking(2)
                .foregroundStyle(Theme.textSecondary)
                .lineLimit(1)
        }
    }

    /// The station's logo in the corner of its song's picture, so the
    /// station shows while its song's picture does. Not while the picture
    /// is the logo itself.
    @ViewBuilder
    private var logoBadge: some View {
        if showsLogoBadge {
            let shape = RoundedRectangle(cornerRadius: AmbientLayout.badgeCornerRadius,
                                         style: .continuous)
            StationArtwork(
                station: station,
                cornerRadius: AmbientLayout.badgeCornerRadius,
                targetSize: CGSize(width: AmbientLayout.badgeSide,
                                   height: AmbientLayout.badgeSide),
                showsLogo: true
            )
            .overlay(shape.strokeBorder(.white.opacity(0.9), lineWidth: 3))
            .shadow(color: .black.opacity(0.4), radius: 8, y: 3)
            .padding(AmbientLayout.badgeInset)
            .transition(.opacity)
        }
    }

    /// The picture is what plays, not the station's logo: its song's, or
    /// a playlist item's.
    private var showsLogoBadge: Bool {
        guard !leadsWithStation, station.thumbnailUrl != nil else { return false }
        let picture = station.kind == .playlist
            ? player.currentPlaylistItem?.thumbnailUrl
            : station.songThumbnailUrl
        return !(picture ?? "").isEmpty
    }

    /// Under the lines: the page's buttons' room on the station page;
    /// elsewhere as much as puts the lines in the middle of the picture's
    /// height (the user: "when the controls are hidden, move the displayed
    /// metadata … aligned with the station thumbnail, like in the middle").
    private var roomUnder: CGFloat {
        isStationPage ? AmbientLayout.controlsRoom : AmbientLayout.centringRoom
    }

    /// Without an artist, the two lines left stand lower, centred: beside
    /// the picture at rest, between the band's top and the buttons on the
    /// station page (the user: "when the artist is empty, move the metadata
    /// a bit lower.. so that it's centered properly.. and also when the
    /// controls are displayed"). An offset: the band and the buttons keep
    /// their places.
    private var centringShift: CGFloat {
        guard hasNoArtist else { return 0 }
        let emptyLine = AmbientLayout.artistHeight + AmbientLayout.lineGap
        let room = isStationPage ? emptyLine + AmbientLayout.controlsGap : emptyLine
        return (room / 2).rounded()
    }

    /// No artist's line: on the station page a playlist item's progress
    /// stands there (`HomeChrome`).
    private var hasNoArtist: Bool {
        artist.isEmpty && !showsItemProgress
    }

    /// The station page's band shows a playlist item's progress in the
    /// artist's line.
    private var showsItemProgress: Bool {
        isStationPage && HomeHeroText.hasScrubber(
            station,
            isCurrent: player.currentStation?.id == station.id,
            playsItem: player.currentPlaylistItem != nil
        )
    }

    private var songTitle: String { NowPlayingLines.song(station, player: player) }

    private var hasSong: Bool { !songTitle.isEmpty }

    /// The song; the station's name without one, and while the band leads
    /// with the station.
    /// A playlist of YouTube clips plays nothing here: its band asks for a
    /// clip (`PlaylistShelf` over it), its name the line above.
    private var title: String {
        if station.hasOnlyUnplayableItems, !leadsWithStation { return "Alege un clip" }
        return hasSong && !leadsWithStation ? songTitle : station.title
    }

    /// The artist; while the band leads with the station, the song under
    /// its name. On the station page, a playlist item's progress stands
    /// in its place.
    private var artist: String {
        if showsItemProgress { return "" }
        if station.hasOnlyUnplayableItems, !leadsWithStation { return station.youTubeClipsLine }
        return leadsWithStation ? playingLine : NowPlayingLines.artist(station)
    }

    /// What the station plays, under its name: "Acum: song · artist".
    private var playingLine: String {
        guard hasSong else { return "" }
        let artist = NowPlayingLines.artist(station)
        return "Acum: " + (artist.isEmpty ? songTitle : "\(songTitle) · \(artist)")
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
    /// Shows after `RestDelay.soon` while the main screen's focus is on
    /// the player (`PlayerFocus`).
    var restsSoonOnPlayer = false
    /// Told when it starts to rest, when a press wakes it and when it has
    /// gone: in the same update, so the screen under it changes in the same
    /// frame.
    var onRest: ((RestPhase) -> Void)?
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
        condition: @escaping () -> Bool = { true },
        onWake: (() -> Void)? = nil,
        onRest: ((RestPhase) -> Void)? = nil,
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
                content().transition(.opacity)
            }
        }
        // Comes as a cut (the user: "the transition to screen saver should
        // be a cut"; it faded in over 2.4 s), goes softly on a press.
        .animation(isShowing ? nil : .easeInOut(duration: 1.0), value: isShowing)
        .overlay {
            // Out of that fade, gone with the rest at once: faded out with
            // the content, the invisible catcher stayed in the focus's reach
            // for that second, Right from play went to it, and once it was
            // gone the focus fell to the page's first button (the user:
            // "after i wake up and i just press the right button, it goes to
            // the first item, that's a bug").
            if isShowing { WakeCatcher(backLeaves: backLeaves) }
        }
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
        onRest?(.resting)
    }

    /// A press or swipe: without `onWake` it goes at once; with it, once
    /// the press is up (`finishWaking`).
    private func wake() {
        onRest?(.waking)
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
        onRest?(.gone)
    }
}

/// How long the remote rests before the resting screen shows.
enum RestDelay {
    /// After a station is tuned in from a card, and on the player's
    /// buttons, a radio's or a video's: 3 s without a press (the user:
    /// "reduce the display of the screensaver to be faster at 3s"; 5 s for
    /// a radio before); the listener's own delay when shorter. The corner,
    /// its menu and the rows keep the listener's delay.
    static let soon: TimeInterval = 5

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
            }
        }
        .animation(.easeInOut(duration: 1.2), value: modes.isAsleep)
        // Out of the fade, as the resting screen's (`IdleOverlay`): the
        // focus never lands on it once a press woke the screen.
        .overlay {
            if isEnabled, modes.isAsleep { WakeCatcher() }
        }
        .onChange(of: activity.lastActivity) { _, _ in
            if modes.isAsleep { modes.wake() }
        }
    }
}
