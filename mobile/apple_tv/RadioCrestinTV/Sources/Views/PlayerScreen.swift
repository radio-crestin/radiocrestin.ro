import SwiftUI

/// What the playing screen shows. These are the screen's names (the user:
/// "name each state of the screen here so i can use it"):
///
/// - **Banner**: the station page. The picture full screen and, at the
///   bottom, the band on glass: the station's picture, the song, its
///   artist, the station, and the page's buttons (`HomeChrome`), with the
///   corner's buttons at the top.
/// - **Rest**: the Banner resting, playing or paused: the buttons and the
///   glass gone, the clock at the top, "În pauză" when paused.
/// - **Verse**: nothing has played for a while: the verse of the day, and
///   the station played last on a pane of glass, which a click plays.
/// - **Video alone**: a TV or video station resting: the video alone.
///
/// The home screen's rows are the **List** (`HomeView`).
enum PlayerScreenState: Equatable {
    case banner, rest, verse, videoAlone

    /// - Parameters:
    ///   - isResting: the remote rests (`PlayerScreenModel`).
    ///   - showsVerse: nothing has played for the verse's delay.
    ///   - hasCurrentStation: a station is tuned in; without one, resting
    ///     shows the verse at once.
    static func of(
        isResting: Bool,
        showsVerse: Bool,
        hasVerse: Bool,
        hasCurrentStation: Bool,
        showsVideoAlone: Bool
    ) -> Self {
        guard isResting else { return .banner }
        if showsVideoAlone { return .videoAlone }
        if hasVerse, showsVerse || !hasCurrentStation { return .verse }
        return .rest
    }

    var showsClock: Bool { self == .rest || self == .verse }
    var showsBand: Bool { self == .banner || self == .rest }
}

/// How the playing screen goes from one state to the next.
enum PlayerScreenMotion: Equatable {
    /// In the next frame: the List resting (the user: "the transition to screen saver should be a
    /// cut").
    case cut
    /// The buttons, the glass and the clock fade; nothing moves (the user:
    /// "nicely back into the screen saver while playing").
    case fade(TimeInterval)
    /// The verse's glass pane grows into the band, or the band's glass
    /// shrinks into the pane (the user: "make it like glass to extend into
    /// that short view").
    case morph(TimeInterval)

    /// From the Banner, or the List, into a resting state.
    static func resting(onPage: Bool) -> Self { onPage ? .fade(0.6) : .cut }

    /// Back to the Banner at a press.
    static func waking(from state: PlayerScreenState) -> Self {
        state == .verse ? .morph(0.8) : .fade(0.3)
    }

    /// From Rest into the Verse, once nothing has played for its delay.
    static let toVerse: Self = .morph(1.2)

    var animation: Animation? {
        switch self {
        case .cut: nil
        case .fade(let duration): .easeInOut(duration: duration)
        case .morph(let duration): .smooth(duration: duration)
        }
    }

    /// `change` as this motion.
    @MainActor
    func perform(_ change: () -> Void) {
        var transaction = Transaction(animation: animation)
        transaction.disablesAnimations = self == .cut
        withTransaction(transaction, change)
    }
}

/// Where the resting screen's timer is (`IdleOverlay`).
enum RestPhase {
    /// It rests.
    case resting
    /// A press woke it: the screen under it takes the focus back.
    case waking
    /// It has gone.
    case gone
}

/// Where the playing screen is, for the screen (`PlayerScreen`), the page's
/// buttons (`HomeChrome`), the home screen (`HomeView`) and the resting
/// screen's timer (`HomeScreensaver`). Each change moves the screen as
/// `PlayerScreenMotion` says.
@MainActor
final class PlayerScreenModel: ObservableObject {
    static let shared = PlayerScreenModel()

    /// The station page shows, over the List.
    @Published private(set) var isPageShown = false
    /// The remote rests: Rest, Verse or Video alone.
    @Published private(set) var isResting = false
    /// The screen covers the List: from the rest until it has gone, after
    /// the press that woke it.
    @Published private(set) var isUp = false
    /// Nothing has played for the verse's delay.
    @Published private(set) var showsVerse = false
    /// A playlist's items show over the page, open by default: the screen
    /// does not rest under them, where a rest nobody sees took the next
    /// press.
    @Published private(set) var showsList = false
    /// What the screen shows (`PlayerScreen`).
    private(set) var shown: PlayerScreenState = .banner
    /// What it showed when a press woke it.
    private(set) var wokeFrom: PlayerScreenState?

    func pageShown(_ shown: Bool) {
        if isPageShown != shown { isPageShown = shown }
    }

    func listShown(_ shown: Bool) {
        if showsList != shown { showsList = shown }
    }

    func showing(_ state: PlayerScreenState) {
        shown = state
    }

    func rest(_ phase: RestPhase) {
        switch phase {
        case .resting:
            guard !isResting else { return }
            PlayerScreenMotion.resting(onPage: isPageShown).perform {
                isResting = true
                isUp = true
            }
        case .waking:
            guard isResting else { return }
            wokeFrom = shown
            PlayerScreenMotion.waking(from: shown).perform {
                isResting = false
                showsVerse = false
            }
        case .gone:
            PlayerScreenMotion.cut.perform {
                isResting = false
                showsVerse = false
                isUp = false
            }
        }
    }

    /// The verse's delay is up.
    func showVerse() {
        guard isResting, !showsVerse else { return }
        PlayerScreenMotion.toVerse.perform { showsVerse = true }
    }

    /// A station started while the verse shows: it takes the verse's place.
    func hideVerse() {
        guard showsVerse else { return }
        PlayerScreenMotion.toVerse.perform { showsVerse = false }
    }
}

/// The playing screen: Banner, Rest, Verse or Video alone
/// (`PlayerScreenState`), one view, so each state turns into the next in
/// place (the user: "combine all these in a single screen with different
/// states so that it's easier to maintain"). The station page shows it
/// under its buttons (`HomeChrome`); the home screen rests into it, also
/// from the List.
struct PlayerScreen: View {
    @ObservedObject var appState: AppState
    @ObservedObject var player: AudioPlayer
    @ObservedObject var gallery: BackgroundGallery
    @ObservedObject var ambient: AmbientSettings
    @ObservedObject var verses: DailyVerseStore
    @ObservedObject var nightModes: NightModes
    let shelves: [StationShelf]

    @ObservedObject private var model = PlayerScreenModel.shared
    @Namespace private var glass
    /// The video that has played since the screen rested, so a stall in it
    /// keeps its frame rather than bringing the band back.
    @State private var playedVideo: PlayingVideo?
    /// The verse's picture with "Orice imagine" (`VerseBackground.anyPicture`).
    @State private var anyPicture: BackgroundGallery.Picture?
    /// The last channel change while the remote rested: the video, alone
    /// once it plays, names it then (`NowPlayingFlash`).
    @State private var channelChangedAt: Date?

    @Environment(\.displayScale) private var displayScale

    var body: some View {
        let station = appState.homeHero(in: shelves)?.station
        let state = screenState
        ZStack {
            PlayerBackdrop(state: state, station: station, player: player,
                           gallery: gallery, versePicture: versePicture)
            credit(state)
            if state == .videoAlone || namesNewChannel(state) {
                NowPlayingFlash(station: appState.currentStation, player: player,
                                changedAt: channelChangedAt,
                                holds: state != .videoAlone)
            } else {
                content(state, station: station)
            }
        }
        .brandInCorner(isShown: state != .videoAlone)
        .overlay { nightDim }
        .ignoresSafeArea()
        .background {
            VerseTimer(player: player, delay: ambient.verseDelay, isResting: model.isResting)
        }
        .onChange(of: state, initial: true) { _, state in model.showing(state) }
        // Previous / next while the remote rests keep it resting: the band
        // shows the new station, without its buttons. A pause brings them
        // (the user: "when the player controls are not displayed, don't
        // display them when pressing next or previous.. only when moving
        // from buttons or pause").
        .onChange(of: appState.isPlaybackPaused) { _, paused in
            if paused, model.isResting { ActivityMonitor.shared.wake() }
        }
        .onChange(of: appState.currentStation?.id) { old, new in
            if model.isResting, old != nil, new != old { channelChangedAt = Date() }
        }
        .onChange(of: player.playlistIndex) {
            if model.isResting { channelChangedAt = Date() }
        }
        .onChange(of: player.isPlaying, initial: true) {
            if player.isPlaying, player.isVideoContent { playedVideo = currentVideo }
        }
        .onChange(of: gallery.current) { _, _ in
            anyPicture = gallery.anyPicture(other: anyPicture)
        }
        .onAppear { anyPicture = gallery.anyPicture() }
        // Another station's band replaces the last one's as a cut, its logo
        // from memory (`StationLogos`), and for the two stations each way,
        // its song's picture too (`prefetchNeighbours`).
        .task(id: station?.id) { await prefetchNeighbours(of: station) }
    }

    private var screenState: PlayerScreenState {
        .of(
            isResting: model.isResting,
            showsVerse: model.showsVerse,
            hasVerse: verses.verse != nil,
            hasCurrentStation: appState.currentStation != nil,
            showsVideoAlone: VideoRest.showsVideoAlone(
                isVideo: player.isVideoContent, state: player.state,
                hasPlayed: playedVideo == currentVideo
            )
        )
    }

    // MARK: - Content

    /// The clock at the top, the lyrics or the verse in the middle, and the
    /// band or the verse's pane at the bottom.
    private func content(_ state: PlayerScreenState, station: Station?) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(alignment: .top) {
                Spacer()
                // Its room kept: nothing under it moves as it comes.
                AmbientClock()
                    .opacity(state.showsClock ? 1 : 0)
            }
            // Over the room above the band, out of the layout: however
            // tall, the lyrics never push the band. The room's whole width:
            // a spacer has none, and the verse took 160 pt of it.
            Color.clear
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .overlay(alignment: state == .verse ? .center : .bottomLeading) {
                    middle(state, station: station)
                }
            bottomRow(state, station: station)
        }
        .padding(.horizontal, AmbientLayout.sideInset)
        .padding(.top, 60)
        .padding(.bottom, AmbientLayout.bottomInset)
    }

    @ViewBuilder
    private func middle(_ state: PlayerScreenState, station: Station?) -> some View {
        if state == .verse, let verse = verses.verse {
            VerseText(verse: verse, station: verseStation)
                .transition(.opacity)
        } else if state.showsBand {
            lyrics(of: station).block
                .transition(.opacity)
        }
    }

    @ViewBuilder
    private func bottomRow(_ state: PlayerScreenState, station: Station?) -> some View {
        if state == .verse {
            HStack(alignment: .bottom) {
                if let station = verseStation {
                    VerseStation(station: station, playback: verseStationPlayback, glass: glass)
                        .layoutPriority(1)
                }
                Spacer(minLength: 0)
            }
            .transition(.opacity)
        } else if state.showsBand, let station {
            HStack(alignment: .bottom) {
                // The song takes the row up to the credit, which keeps its
                // whole width.
                AmbientNowPlaying(station: station, player: player,
                                  showsLyricsNotice: lyrics(of: station).showsNotice,
                                  isStationPage: state == .banner,
                                  glass: glass, shelves: shelves)
                    .layoutPriority(1)
                // The credit's room, past the band's glass: the credit
                // itself lies under it (`credit`).
                Spacer(minLength: Theme.Spacing.xxl)
            }
            .background {
                // Under the song and the page's buttons while they show,
                // as tvOS's own info panel; resting, the lines lie on the
                // picture. Kept, clear, for the verse's pane to grow from.
                GlassPane(cornerRadius: BandGlass.cornerRadius)
                    .matchedGeometryEffect(id: GlassID.pane, in: glass)
                    .padding(BandGlass.overhang)
                    .opacity(state == .banner ? 1 : 0)
            }
            .transition(.opacity)
        }
    }

    /// The picture's photographer in the lower right corner, under the
    /// band's glass (the user: "the unsplash credit should be behind the
    /// displayed info"): legible while the screen rests, blurred under the
    /// Banner's glass.
    @ViewBuilder
    private func credit(_ state: PlayerScreenState) -> some View {
        Group {
            switch state {
            case .verse: PictureCredit(picture: versePicture.credited)
            case .banner, .rest: BackdropCredit(picture: gallery.current)
            case .videoAlone: EmptyView()
            }
        }
        .fixedSize()
        .padding(.trailing, AmbientLayout.sideInset)
        .padding(.bottom, AmbientLayout.bottomInset)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .bottomTrailing)
    }

    private func lyrics(of station: Station?) -> BandLyrics {
        BandLyrics(
            station: station,
            player: player,
            source: AmbientLyricsSource(heardClock: appState.heardClock,
                                        showsWords: ambient.showsRestingLyrics)
        )
    }

    /// Darker in the night hours, only while the remote rests.
    private var nightDim: some View {
        Color.black
            .opacity(model.isResting && nightModes.isNightTime ? nightModes.nightDim : 0)
            .allowsHitTesting(false)
            .animation(.easeInOut(duration: 2), value: nightModes.isNightTime)
    }

    // MARK: - The verse

    /// The station played last, on the verse's pane.
    private var verseStation: Station? { appState.homeHero(in: shelves)?.station }

    private var verseStationPlayback: StationCard.Playback {
        verseStation?.id == appState.currentStation?.id && player.isPaused ? .paused : .notCurrent
    }

    private var versePicture: VersePicture {
        VersePicture(verse: verses.verse, background: ambient.verseBackground,
                     gallery: gallery.current, anyPicture: anyPicture)
    }

    // MARK: - Video alone

    /// A channel tuned in while the remote rested, its video still loading:
    /// the band that names it stands from the press until the video has
    /// shown for a while, one band (`NowPlayingFlash`), not the resting
    /// screen's lines first and the band again (the user: "it's displaying
    /// the controls kind of two times.. it should be onces").
    private func namesNewChannel(_ state: PlayerScreenState) -> Bool {
        guard state == .rest, player.isVideoContent, player.wantsToPlay,
              playedVideo != currentVideo, let channelChangedAt else { return false }
        return Date().timeIntervalSince(channelChangedAt) < NowPlayingFlash.latestNaming
    }

    private struct PlayingVideo: Equatable {
        let stationId: Int?
        let item: Int
    }

    private var currentVideo: PlayingVideo {
        PlayingVideo(stationId: appState.currentStation?.id, item: player.playlistIndex)
    }

    // MARK: - Previous / next

    /// The pictures of the two stations before and after, as the band asks
    /// for them: previous / next shows the new station's on the first
    /// frame, also at the second press of a quick run (the user: "the
    /// station thumbnail, very low latency").
    private func prefetchNeighbours(of station: Station?) async {
        guard let station else { return }
        let next = appState.nextStation(after: station)
        let previous = appState.previousStation(before: station)
        let neighbours = [
            next, previous,
            next.flatMap { appState.nextStation(after: $0) },
            previous.flatMap { appState.previousStation(before: $0) },
        ].compactMap { $0 }.filter { $0.id != station.id }
        let requests = neighbours.map {
            StationArtwork.urls(for: $0, width: HomeLayout.tilePictureWidth, scale: displayScale)
        }
        await withTaskGroup(of: Void.self) { group in
            for urls in requests {
                group.addTask { @MainActor in _ = await ArtworkLoader.shared.image(for: urls) }
            }
        }
    }
}

/// The band's glass, as the verse's pane's.
enum BandGlass {
    static let cornerRadius: CGFloat = 30
    /// Past the band's lines and buttons: room around them, and under the
    /// play button for its name.
    static let overhang = EdgeInsets(top: -26, leading: -26, bottom: -46, trailing: -26)
}

/// The shapes that turn into each other between the Verse and the Banner.
enum GlassID: Hashable {
    case pane, artwork
}

/// Frosted glass, as tvOS draws its panels: the verse's pane, the band.
struct GlassPane: View {
    let cornerRadius: CGFloat

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
        shape
            .fill(.ultraThinMaterial)
            .overlay(shape.strokeBorder(.white.opacity(0.18), lineWidth: 1.5))
            .environment(\.colorScheme, .dark)
            .accessibilityHidden(true)
    }
}

/// Counts down to the Verse while the remote rests and nothing plays. A
/// view of its own: it follows every press (`ActivityMonitor`), which the
/// screen need not.
private struct VerseTimer: View {
    @ObservedObject var player: AudioPlayer
    let delay: TimeInterval
    let isResting: Bool

    @ObservedObject private var activity = ActivityMonitor.shared

    var body: some View {
        Color.clear
            .task(id: Wait(since: activity.lastActivity, stoppedAt: player.stoppedPlayingAt,
                           isPlaying: player.wantsToPlay, isResting: isResting)) {
                await waitForVerse()
            }
    }

    private struct Wait: Equatable {
        let since: Date
        let stoppedAt: Date
        let isPlaying: Bool
        let isResting: Bool
    }

    /// The verse once nothing has been pressed and nothing has played for
    /// its delay: a pause shows the paused station first. A station that
    /// starts playing takes the verse's place, unless a press is waking the
    /// screen: a click on the verse starts its station as the screen goes,
    /// from the verse (the user: "from Bible verse, don't go through screen
    /// saver … go directly to station page").
    private func waitForVerse() async {
        let model = PlayerScreenModel.shared
        if player.wantsToPlay, activity.swallowsNextInput { model.hideVerse() }
        guard isResting, delay > 0, !player.wantsToPlay, !model.showsVerse else { return }
        let restingSince = max(activity.lastActivity, player.stoppedPlayingAt)
        let left = restingSince.addingTimeInterval(delay).timeIntervalSinceNow
        if left > 0 { try? await Task.sleep(for: .seconds(left)) }
        guard !Task.isCancelled else { return }
        model.showVerse()
    }
}

/// What lies behind the playing screen: the picture of the hour, the fire,
/// the video, or the verse's picture, and the shade its text needs.
private struct PlayerBackdrop: View {
    let state: PlayerScreenState
    let station: Station?
    @ObservedObject var player: AudioPlayer
    @ObservedObject var gallery: BackgroundGallery
    let versePicture: VersePicture

    @ObservedObject private var fire = Fireplace.shared
    /// The video's layer has a frame to show.
    @State private var isVideoReady = false

    var body: some View {
        ZStack {
            Theme.background
            // While the fireplace burns, the fire alone: no picture under it
            // to show through.
            if !fire.isShowing {
                BackgroundPicture(gallery: gallery, fallback: station)
            }
            FireplaceBackdrop(fadesIn: false)
            if loadsVideo {
                VideoSurfaceView(player: player.avPlayer) { isVideoReady = $0 }
                    .opacity(showsVideo ? 1 : 0)
                LinearGradient(
                    colors: [.black.opacity(0.8), .black.opacity(0.35), .black.opacity(0.9)],
                    startPoint: .top, endPoint: .bottom
                )
                .opacity(showsVideo && state != .videoAlone ? 1 : 0)
            }
            if state == .verse, let url = versePicture.url {
                ArtworkImage(urls: [url], fade: .easeInOut(duration: 1.6))
                    .transition(.opacity)
            }
            AmbientShade()
                .opacity(state.showsBand ? 1 : 0)
            // The verse sits in the middle: the whole picture dimmed, more
            // at the centre than at the edges.
            RadialGradient(
                colors: [.black.opacity(0.62), .black.opacity(0.38)],
                center: .center, startRadius: 0, endRadius: 1100
            )
            .opacity(state == .verse ? 1 : 0)
        }
        // The picture of the hour turns into the video once its first frame
        // is there, never into black (the user: "it's displayed the
        // background, then change to black and then to video.. it should
        // have a nice transition").
        .animation(.easeInOut(duration: 0.8), value: showsVideo)
        .onChange(of: loadsVideo) { _, loads in
            if !loads { isVideoReady = false }
        }
        .accessibilityHidden(true)
    }

    /// A video's layer, hidden until it shows: it loads under the picture
    /// while its station rests, before it plays.
    private var loadsVideo: Bool {
        player.isVideoContent && state != .verse
    }

    /// A video plays behind the Banner and alone, once it has a frame;
    /// until then, and while it rests paused, the picture of the hour.
    private var showsVideo: Bool {
        loadsVideo && isVideoReady && state != .rest
    }
}
