import SwiftUI

/// Top-level app surface: the home screen (`HomeView`), with Now Playing
/// and Settings presented over it.
///
/// The home screen took the place of a top tab bar ("Posturi", "Favorite",
/// "Recente", "Setări"): the favorites are a row on it now, the station
/// played last shows at its top, and Settings is a button there too.
///
/// A press on a radio plays it where the listener is; a press on the
/// station that plays, or the last of the hero's buttons, opens Now
/// Playing (see `StationPress`). Now Playing is a full-screen cover over
/// the home screen, which stays alive underneath, so Menu returns to the
/// same rows, scrolled where they were, with focus on the card or the
/// button that opened it.
/// Swapping the whole root lost both; an overlay left the screen under it
/// in the focus hierarchy, so Menu there exited the app before Now
/// Playing's `onExitCommand` could fire. A modal takes the screen under
/// it out of the focus hierarchy while it is up.
///
/// It does not observe the audio engine (`playback.player`, which only
/// Now Playing observes): the home screen stays mounted under the cover,
/// and every change of the engine would otherwise rebuild all its rows.
struct RootView: View {
    @StateObject private var appState = AppState()
    @StateObject private var playback = PlaybackCoordinator()
    /// Kept, not observed: only Now Playing shows the ratings.
    @State private var songRatings = SongRatings()
    /// The idle mode's settings and the background pictures; only the
    /// views that show them observe them.
    @StateObject private var ambient = AmbientSettings()
    @StateObject private var gallery = BackgroundGallery()
    @StateObject private var verses = DailyVerseStore()
    @StateObject private var nightModes = NightModes()
    /// Kept, not observed: only the views that show the fire observe it.
    private let fireplace = Fireplace.shared
    /// Counts the asks for the resting screen at once: the corner's
    /// screensaver button, Back while a station plays, a press on the card
    /// of the video that plays.
    @State private var restNow = 0
    /// Counts the tune-ins from a card: the resting screen comes soon after
    /// (`IdleOverlay.soonDelay`).
    @State private var restSoon = 0
    /// Changed when a card tunes a station in: the player takes the focus.
    @State private var playFocus: UUID?
    /// Changed when a card opened a playlist: its items show at once.
    @State private var listRequest: UUID?

    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.displayScale) private var displayScale

    @State private var isNowPlayingPresented = false
    /// The full-screen page closes onto the station page of what plays:
    /// next or previous led to a station that page plays.
    @State private var opensStationPageOnClose = false
    /// Now Playing was opened from the screensaver: it shows the idle
    /// screen first, then fades its controls in (no slide).
    @State private var opensFromScreensaver = false
    @State private var isSettingsPresented = false

    /// The card Now Playing was opened from, to give focus back to it.
    /// Nil when one of the hero's buttons opened it: tvOS gives focus
    /// back to the button by itself.
    @State private var openedCard: OpenedCard?
    @State private var focusRequest: CardFocusRequest?
    @State private var homeRefocus: UUID?

    /// Set when the scene goes to the background, so a return to the
    /// foreground is told apart from closing Control Center (`.inactive`).
    @State private var wasInBackground = false

    /// The station a link asked for before the first catalog listed any.
    @State private var linkedSlug: String?
    @State private var topShelf = TopShelfFeed()

    var body: some View {
        ZStack {
            Theme.background.ignoresSafeArea()
            content
            SystemScreensaverGuard(player: playback.player, nightModes: nightModes)
            HomeScreensaver(
                playback: playback,
                ambient: ambient,
                verses: verses,
                player: playback.player,
                // Now Playing has its own idle mode; Settings none. It rests
                // into the home screen's playing screen: not over the
                // loading or error screen, where nothing plays.
                isEnabled: !isNowPlayingPresented && !isSettingsPresented && showsHome,
                clipsStation: clipsStation,
                showRequest: restNow,
                restSoonRequest: restSoon,
                onWake: wakeFromScreensaver,
                onOpenClips: { present(from: nil, $0) }
            )
            NightCurtain(
                modes: nightModes,
                isEnabled: !isNowPlayingPresented && !isSettingsPresented
            )
        }
        .preferredColorScheme(.dark)
        .onChange(of: nightModes.isAsleep) { _, asleep in
            if asleep { fallAsleep() }
        }
        .onChange(of: appState.currentStation?.id) { _, _ in
            leaveFullScreenForStationPage()
        }
        .onChange(of: nightModes.isNightTime, initial: true) { _, night in
            gallery.forceNight(night)
        }
        .fullScreenCover(
            isPresented: $isNowPlayingPresented,
            onDismiss: nowPlayingClosed
        ) {
            NowPlayingScreen(
                appState: appState,
                player: playback.player,
                playback: playback,
                songRatings: songRatings,
                ambient: ambient,
                gallery: gallery,
                opensResting: opensFromScreensaver,
                nightModes: nightModes,
                onBack: { isNowPlayingPresented = false }
            )
        }
        .fullScreenCover(isPresented: $isSettingsPresented) {
            SettingsScreen(
                seekMode: $appState.seekMode,
                stationFilter: $appState.stationFilter,
                homeDisplay: $appState.homeDisplay,
                catalog: appState,
                ambient: ambient,
                nightModes: nightModes,
                fireplace: fireplace.settings,
                fireplaceFiles: fireplace.videos,
                playback: playback,
                onBack: { isSettingsPresented = false }
            )
        }
        .task {
            // The window exists once the first view shows.
            ActivityMonitor.shared.installOnAllWindows()
            // The resting screen rests on, with the new station.
            ChannelButtonRecognizer.installOnAllWindows { playback.step(by: $0) }
            playback.start(appState: appState, songRatings: songRatings)
            fireplace.follow(playback.player)
            topShelf.follow(appState)
            StationLogos.shared.follow(appState, scale: displayScale)
            gallery.rotate(every: ambient.pictureInterval)
            verses.keepCurrent()
            #if DEBUG
            if let link = DebugLaunch.stationLink { open(link) }
            if let delay = DebugLaunch.clickAfter {
                Task {
                    try? await Task.sleep(for: .seconds(delay))
                    await DebugLaunch.click()
                }
            }
            if let delay = DebugLaunch.pauseAfter {
                Task {
                    try? await Task.sleep(for: .seconds(delay))
                    playback.togglePlayback()
                }
            }
            for delay in DebugLaunch.nextAfter {
                Task {
                    try? await Task.sleep(for: .seconds(delay))
                    playback.step(by: 1)
                }
            }
            if let delay = DebugLaunch.wakeAfter {
                Task {
                    try? await Task.sleep(for: .seconds(delay))
                    ActivityMonitor.shared.wake()
                }
            }
            #endif
            async let pictures: Void = gallery.refresh()
            async let videos: Void = fireplace.refresh()
            await appState.loadStations()
            await pictures
            await videos
        }
        .onChange(of: scenePhase) { _, phase in
            handleScenePhase(phase)
        }
        .onOpenURL(perform: open)
        .onChange(of: appState.stations.isEmpty) { _, isEmpty in
            if !isEmpty, let slug = linkedSlug { playLinked(slug) }
        }
        .onChange(of: ambient.pictureInterval) { _, interval in
            gallery.rotate(every: interval)
        }
        // Outermost, so the full-screen covers get it too.
        .environment(\.maintenanceNotice, appState.maintenance)
    }

    /// The home screen shows: not the loading or the error screen.
    private var showsHome: Bool {
        !(appState.stations.isEmpty && (appState.isLoading || appState.loadError != nil))
    }

    @ViewBuilder
    private var content: some View {
        if appState.stations.isEmpty && appState.isLoading {
            LoadingState()
        } else if appState.stations.isEmpty, let error = appState.loadError {
            ErrorState(message: error) {
                Task { await appState.loadStations() }
            }
        } else {
            HomeView(
                appState: appState,
                focusRequest: focusRequest,
                refocus: homeRefocus,
                playFocus: playFocus,
                listRequest: listRequest,
                player: playback.player,
                songRatings: songRatings,
                nightModes: nightModes,
                ambient: ambient,
                gallery: gallery,
                verses: verses,
                onCommand: handle,
                onOpenSettings: { isSettingsPresented = true }
            )
            // Siri Remote Play/Pause anywhere on the home screen toggles
            // the current station. Now Playing is modal, so it never
            // fires together with the handler there.
            .onPlayPauseCommand(perform: playPauseOrOpenClips)
        }
    }

    // MARK: - Navigation

    private func handle(_ command: HomeCommand) {
        let timeline = StationStartTimeline.shared
        timeline.pressed()
        defer { timeline.handled() }
        switch command {
        case let .press(station, shelf):
            pressed(station, in: shelf)
        case let .playPause(station):
            // The hero shows the station that plays, or after a launch
            // the one that will: its button starts that one.
            playPause {
                let wasCurrent = tuneIn(station)
                if station.showsFullScreen {
                    present(from: nil, station)
                } else if wasCurrent {
                    playback.togglePlayback()
                }
            }
        case let .skip(station, step):
            // A playlist's items first, then the station before or after.
            let toStation = { skipStation(from: station, by: step) }
            if station.kind == .playlist, appState.currentStation?.id == station.id {
                step > 0
                    ? PlaylistStep.next(playback.player, orStation: toStation)
                    : PlaylistStep.previous(playback.player, orStation: toStation)
            } else {
                toStation()
            }
        case let .openPlayer(station):
            tuneIn(station)
            present(from: nil, station)
        }
    }

    /// Play or pause, from the player's button or the remote's key. A
    /// video that starts shows alone at once, as the user asked ("when i
    /// press play, make sure the video can be seen directly"): the same
    /// resting screen as Back's. A pause leaves the screen as it is, on
    /// the paused video.
    private func playPause(_ toggle: () -> Void) {
        let wasPlaying = playback.wantsToPlay
        toggle()
        guard !wasPlaying else { return }
        Task { @MainActor in
            // The engine takes the station a moment after a tune-in.
            try? await Task.sleep(for: .milliseconds(150))
            if playback.wantsToPlay, playback.player.isVideoContent {
                restNow += 1
            }
        }
    }

    private func skipStation(from station: Station, by step: Int) {
        let next = step > 0
            ? appState.nextStation(after: station)
            : appState.previousStation(before: station)
        guard let next else { return }
        tuneIn(next)
        if next.showsFullScreen { present(from: nil, next) }
    }

    /// A press on the card of `station`, in `shelf`: previous / next walk
    /// the home screen as it is shown from then on (`homeOrder`).
    private func pressed(_ station: Station, in shelf: StationShelf) {
        let wasCurrent = tuneIn(station, order: appState.homeOrder)
        switch StationPress.action(
            showsFullScreen: station.showsFullScreen,
            isCurrent: wasCurrent,
            wantsToPlay: playback.wantsToPlay,
            showsVideo: playback.player.isVideoContent
        ) {
        case .tuneIn: settleOnPlayer(station)
        case .resume:
            playback.resume()
            settleOnPlayer(station)
        case .watch:
            if station.kind == .playlist { settleOnPlayer(station) } else { restNow += 1 }
        case .openPlayer: present(from: shelf, station)
        }
    }

    /// After a tune-in from a card: the station page opens, play in focus;
    /// with nothing pressed for a few seconds, the screen rests (the video
    /// alone, or the radio's resting screen). A playlist's items show at
    /// once, to pick one (the user: "when there is a playlist, open it
    /// directly … that should be the default behaviour").
    private func settleOnPlayer(_ station: Station) {
        playFocus = UUID()
        if station.kind == .playlist {
            listRequest = UUID()
        } else {
            restSoon += 1
        }
    }

    /// A `radiocrestin://<slug>` link, from the Top Shelf: the app opens,
    /// or comes to the front, playing the station on its playing screen. Before the first
    /// catalog, the station waits for it.
    private func open(_ url: URL) {
        guard let slug = StationDeepLink.slug(in: url) else { return }
        if appState.stations.isEmpty {
            linkedSlug = slug
        } else {
            playLinked(slug)
        }
    }

    /// Plays the station of `slug` as a press on its card does, in its row
    /// (see `AppState.linkedStation`): it starts, goes on if it plays
    /// already, or plays again if paused. Settings, which a press on the
    /// Top Shelf left open behind it, closes, so the station shows.
    private func playLinked(_ slug: String) {
        linkedSlug = nil
        guard let linked = appState.linkedStation(slug: slug) else { return }
        isSettingsPresented = false
        if let shelf = linked.shelf {
            pressed(linked.station, in: shelf)
        } else if tuneIn(linked.station) {
            playback.resume()
        }
        // Opened from the Apple TV's home screen to listen or watch: the
        // playing screen at once (the video alone, or the radio's), once
        // the press above has settled the focus on the player. A
        // playlist's items show instead, to pick one.
        guard linked.station.kind != .playlist else { return }
        Task {
            try? await Task.sleep(for: .milliseconds(400))
            restNow += 1
        }
    }

    /// Makes `station` the current one, which starts it. Returns whether
    /// it already was.
    ///
    /// Tuning in counts a play: once per station, not again for the
    /// press that opens Now Playing on it or pauses it.
    ///
    /// - Parameter order: the home screen as shown when the station's
    ///   card was pressed, which previous / next walk from then on. Nil for the hero's
    ///   buttons, which keep the order there is, as Now Playing's do.
    @discardableResult
    private func tuneIn(_ station: Station, order: [Int]? = nil) -> Bool {
        guard appState.currentStation?.id != station.id else {
            if let order {
                appState.browse(order)
            }
            return true
        }
        appState.selectStation(station, browsingOrder: order)
        return false
    }

    /// Opens Now Playing. `shelf` is the row of the card that was
    /// pressed, nil for one of the hero's buttons.
    /// Play/Pause on the home screen: the station tuned in plays or pauses;
    /// a playlist of YouTube clips, which never plays here, opens its clips
    /// to pick one (the user: "the play button should open the video
    /// selector").
    private func playPauseOrOpenClips() {
        if let clipsStation {
            present(from: nil, clipsStation)
        } else {
            playPause { playback.togglePlayback() }
        }
    }

    /// The station tuned in when it is a playlist of YouTube clips, which
    /// never plays here: the home screen rests into its clips' page, not
    /// onto its logo, which looked like a playback stuck (the user: "test
    /// bcev live still freeze the playback while in screen saver";
    /// "display that playlist so i can pick the video").
    private var clipsStation: Station? {
        guard let station = appState.currentStation, station.showsFullScreen,
              !playback.wantsToPlay else { return nil }
        return station
    }

    private func present(from shelf: StationShelf?, _ station: Station) {
        openedCard = shelf.map { shelf in
            OpenedCard(
                shelf: shelf.id,
                stationId: station.id,
                index: shelf.stations.firstIndex { $0.id == station.id } ?? 0
            )
        }
        isNowPlayingPresented = true
    }

    /// The screensaver ends on the station page of what plays, from where
    /// Back goes to the list. The press that woke it does nothing else, so
    /// what plays goes on; over a paused station a click plays it again
    /// (`AudioPlayer.restWoken`).
    private func wakeFromScreensaver() {
        let byClick = ActivityMonitor.shared.wokeByClick
        if byClick, PlayerScreenModel.shared.wokeFrom == .verse,
           let station = appState.homeHero(in: appState.homeShelves)?.station {
            playFromVerse(station)
        } else {
            playback.player.restWoken(byClick: byClick)
        }
        // On the station page, play in focus, whatever woke it (the user:
        // "when coming back from the screen saver or from the video, focus
        // on the play button all the time"); the list with nothing to show.
        if appState.homeHero(in: appState.homeShelves) != nil {
            playFocus = UUID()
        } else {
            homeRefocus = UUID()
        }
    }

    /// A click on the verse of the day: the station in its corner, the one
    /// the station page shows, starts, as its play button starts it; paused,
    /// it plays on. A playlist of YouTube clips opens its own page.
    private func playFromVerse(_ station: Station) {
        let wasCurrent = tuneIn(station)
        if station.showsFullScreen {
            present(from: nil, station)
        } else if wasCurrent, !playback.wantsToPlay {
            playback.resume()
        }
    }

    /// Now Playing closed: the card it was opened from takes focus back.
    /// Next or previous from the full-screen page (its button, the channel
    /// keys, the iPhone's remote) to a station the station page plays: that
    /// page shows it, play in focus, as when going through the channels
    /// from it (the user: "i want the UX so that the user feel in the same
    /// flow while going through the channels"). A YouTube station stays on
    /// the full-screen page.
    private func leaveFullScreenForStationPage() {
        guard isNowPlayingPresented,
              let station = appState.currentStation, !station.showsFullScreen
        else { return }
        openedCard = nil
        opensStationPageOnClose = true
        isNowPlayingPresented = false
    }

    private func nowPlayingClosed() {
        opensFromScreensaver = false
        if opensStationPageOnClose {
            opensStationPageOnClose = false
            playFocus = UUID()
            return
        }
        let opened = openedCard
        openedCard = nil
        guard let opened else { return }
        let ids = appState.homeShelves
            .first { $0.id == opened.shelf }?
            .stations.map(\.id) ?? []
        guard let target = StationOrder.focusTarget(
            openedId: opened.stationId,
            openedIndex: opened.index,
            in: ids
        ) else { return }
        focusRequest = CardFocusRequest(shelf: opened.shelf, stationId: target)
    }

    /// The sleep timer ran out: the audio pauses and the screen turns
    /// black (`NightCurtain`); the press that wakes it does nothing else.
    private func fallAsleep() {
        if playback.player.wantsToPlay { playback.player.togglePlayPause() }
        isSettingsPresented = false
        ActivityMonitor.shared.swallowsNextInput = true
    }

    private func handleScenePhase(_ phase: ScenePhase) {
        // Opening the app is using it: the idle time starts again. Left
        // from before the app went to the background, it showed the
        // screensaver and the verse of the day at once.
        if phase == .active {
            ActivityMonitor.shared.wake()
        }
        switch phase {
        case .background:
            wasInBackground = true
            // The resting time starts again from leaving the app too.
            ActivityMonitor.shared.wake()
            gallery.stopRotating()
        case .active where wasInBackground:
            wasInBackground = false
            gallery.rotate(every: ambient.pictureInterval)
            Task {
                await appState.onAppResumed()
                await gallery.refresh()
                await fireplace.refresh()
            }
        default:
            break
        }
    }
}

// MARK: - Focus bookkeeping

private struct OpenedCard {
    let shelf: StationShelf.ID
    let stationId: Int
    /// Position in the row when opened: the card now in that place takes
    /// focus if the opened one left the row.
    let index: Int
}

// MARK: - Settings cover

/// Settings, inside its full-screen cover, on the app's background: the
/// cover's own is the system's. Menu closes it, and focus goes back to
/// the button that opened it.
private struct SettingsScreen: View {
    @Binding var seekMode: SeekMode
    @Binding var stationFilter: StationFilter
    @Binding var homeDisplay: HomeDisplay
    let catalog: AppState
    let ambient: AmbientSettings
    let nightModes: NightModes
    let fireplace: FireplaceSettings
    let fireplaceFiles: BackgroundVideoStore
    let playback: PlaybackCoordinator
    let onBack: () -> Void

    var body: some View {
        ZStack {
            Theme.background.ignoresSafeArea()
            SettingsView(
                seekMode: $seekMode,
                stationFilter: $stationFilter,
                homeDisplay: $homeDisplay,
                catalog: catalog,
                ambient: ambient,
                nightModes: nightModes,
                fireplace: fireplace,
                fireplaceFiles: fireplaceFiles,
                playback: playback,
                onBack: onBack
            )
        }
        // Over Settings too, which the root's curtain cannot reach.
        .overlay { NightCurtain(modes: nightModes) }
        .preferredColorScheme(.dark)
        .onExitCommand(perform: onBack)
        // The home screen's handler does not reach into a cover.
        .onPlayPauseCommand { playback.togglePlayback() }
    }
}

// MARK: - Now Playing cover

/// Now Playing for the current station, inside the full-screen cover. It
/// follows `AppState.currentStation`, so previous / next — on screen or
/// from the remote — move it to the new station without presenting again.
private struct NowPlayingScreen: View {
    @ObservedObject var appState: AppState
    @ObservedObject var player: AudioPlayer
    let playback: PlaybackCoordinator
    let songRatings: SongRatings
    let ambient: AmbientSettings
    let gallery: BackgroundGallery
    let opensResting: Bool
    @ObservedObject var nightModes: NightModes
    let onBack: () -> Void

    var body: some View {
        Group {
            if let station = appState.currentStation {
                NowPlayingView(
                    station: station,
                    isFavorite: appState.isFavorite(station),
                    heardClock: appState.heardClock,
                    player: player,
                    songHistory: appState.songHistory,
                    songRatings: songRatings,
                    ambient: ambient,
                    gallery: gallery,
                    opensResting: opensResting,
                    nightModes: nightModes,
                    onBack: onBack,
                    onToggleFavorite: { appState.toggleFavorite(station) },
                    nextStation: appState.nextStation(after: station),
                    onPrev: { playback.skip(by: -1) },
                    onNext: { playback.skip(by: 1) }
                )
                // The video layout handles Play/Pause itself (it also
                // brings its controls back); a handler here as well would
                // toggle twice.
                .onPlayPauseCommand(
                    perform: player.isVideoContent
                        ? nil
                        : { playback.togglePlayback() }
                )
            } else {
                Theme.background
                    .ignoresSafeArea()
                    .onExitCommand(perform: onBack)
            }
        }
        // Over the player, which the root's curtain cannot reach.
        .overlay { NightCurtain(modes: nightModes) }
        .preferredColorScheme(.dark)
    }
}

// MARK: - Screensaver

/// The home screen's resting timer: once nothing has been pressed for the
/// set time while a station plays or is paused, the home screen's playing
/// screen rests (`PlayerScreen`: Rest, Verse, Video alone) until the next
/// press, which this catches. It observes the settings and the remote's use
/// by itself, so the home screen is not redrawn for them.
private struct HomeScreensaver: View {
    let playback: PlaybackCoordinator
    @ObservedObject var ambient: AmbientSettings
    @ObservedObject var verses: DailyVerseStore
    /// Observed: playing or not decides what it rests into.
    @ObservedObject var player: AudioPlayer
    let isEnabled: Bool
    /// A playlist of YouTube clips tuned in: the rest opens its page, which
    /// lists them to pick one, and does not rest itself.
    let clipsStation: Station?
    let showRequest: Int
    let restSoonRequest: Int
    let onWake: () -> Void
    let onOpenClips: (Station) -> Void

    @ObservedObject private var screen = PlayerScreenModel.shared

    var body: some View {
        let rest = HomeRest.plan(isPlaying: player.wantsToPlay, isPaused: player.isPaused,
                                 screensaverDelay: ambient.screensaverDelay,
                                 verseDelay: ambient.verseDelay,
                                 hasClips: clipsStation != nil)
        IdleOverlay(
            delay: rest.delay,
            isEnabled: isEnabled && !screen.showsList,
            showRequest: showRequest,
            restSoonRequest: restSoonRequest,
            restsSoonOnPlayer: rest.soonOnPlayer,
            condition: {
                player.wantsToPlay || player.isPaused || clipsStation != nil || verses.verse != nil
            },
            onWake: onWake,
            onRest: rested
        ) {
            // The home screen's playing screen rests itself (`PlayerScreen`):
            // this one only counts down and catches the press that wakes it.
            Color.clear
        }
        // Its focus catcher holds the focus, out of the home screen's
        // handler: Play/Pause plays or pauses and the screen rests on,
        // marked paused (the user: "when pressing the play/pause button
        // from screen saver don't go into the station page"). A playlist
        // of YouTube clips opens its clips instead, from the verse too
        // (the user: "it's on Bible verse screen and on BCEV Live and
        // nothing is happening").
        .onPlayPauseCommand {
            if let clipsStation {
                onOpenClips(clipsStation)
            } else {
                playback.togglePlayback()
            }
        }
    }

    private func rested(_ phase: RestPhase) {
        if phase == .resting, let clipsStation {
            onOpenClips(clipsStation)
        } else {
            PlayerScreenModel.shared.rest(phase)
        }
    }
}

/// When the home screen rests, by what plays.
enum HomeRest {
    /// Playing: the listener's screensaver delay, `RestDelay.soon` on the
    /// player. Paused: the same, into the paused station's playing screen
    /// (the user: "while being on pause, the screen saver is not
    /// displayed.. it should be displayed after 3s"), or sooner when the
    /// verse's delay is shorter; the verse takes its place after its own
    /// delay. A playlist of YouTube clips: its clips' page, after the
    /// screensaver delay. Nothing tuned in, or the screensaver off: the
    /// verse, after its delay.
    static func plan(isPlaying: Bool, isPaused: Bool, screensaverDelay: TimeInterval,
                     verseDelay: TimeInterval,
                     hasClips: Bool = false) -> (delay: TimeInterval, soonOnPlayer: Bool) {
        if isPlaying { return (screensaverDelay, true) }
        if hasClips, screensaverDelay > 0 { return (screensaverDelay, false) }
        guard isPaused, screensaverDelay > 0 else { return (verseDelay, false) }
        let delay = verseDelay > 0 ? min(screensaverDelay, verseDelay) : screensaverDelay
        return (delay, true)
    }
}

/// What a screen resting over a video shows.
enum VideoRest {
    /// The video alone once it shows a picture: playing, or stalled after
    /// it played. While it loads, or when a channel never starts (its
    /// stream gone: the test TV channel's answered 404), it was a black
    /// screen: the station and its spinner rest instead. Paused, the
    /// station rests marked paused, not a still frame that looks stuck.
    static func showsVideoAlone(isVideo: Bool, state: AudioPlayer.PlaybackState,
                                hasPlayed: Bool) -> Bool {
        guard isVideo else { return false }
        switch state {
        case .playing: return true
        case .paused: return false
        case .connecting, .failed, .idle: return hasPlayed
        }
    }
}

/// Keeps tvOS's own screensaver away while the app is in front: the app
/// rests into its own (`IdleOverlay`). After an hour without a press while
/// nothing plays, the system gets its idle timer back, so the TV can still
/// go to sleep.
private struct SystemScreensaverGuard: View {
    @ObservedObject var player: AudioPlayer
    @ObservedObject var nightModes: NightModes
    @ObservedObject private var activity = ActivityMonitor.shared

    private static let sleepAfter: Duration = .seconds(3600)

    private struct Idle: Equatable {
        let since: Date
        let isPlaying: Bool
        let isAsleep: Bool
    }

    var body: some View {
        Color.clear
            .allowsHitTesting(false)
            .accessibilityHidden(true)
            .task(id: Idle(since: activity.lastActivity,
                           isPlaying: player.wantsToPlay,
                           isAsleep: nightModes.isAsleep)) {
                // Asleep, the TV may go to sleep too.
                guard !nightModes.isAsleep else {
                    UIApplication.shared.isIdleTimerDisabled = false
                    return
                }
                UIApplication.shared.isIdleTimerDisabled = true
                guard !player.wantsToPlay else { return }
                try? await Task.sleep(for: Self.sleepAfter)
                guard !Task.isCancelled else { return }
                UIApplication.shared.isIdleTimerDisabled = false
            }
    }
}

// MARK: - Loading and error

private struct LoadingState: View {
    var body: some View {
        VStack(spacing: Theme.Spacing.lg) {
            ProgressView()
                .controlSize(.large)
                .tint(Theme.primary)
            Text("Se încarcă posturile…")
                .font(.system(size: 24))
                .foregroundStyle(Theme.textSecondary)
        }
    }
}

private struct ErrorState: View {
    let message: String
    let onRetry: () -> Void

    var body: some View {
        VStack(spacing: Theme.Spacing.lg) {
            Image(systemName: "exclamationmark.triangle.fill")
                .font(.system(size: 80))
                .foregroundStyle(.yellow)
            Text("Nu am putut încărca posturile")
                .font(.system(size: 32, weight: .semibold))
                .foregroundStyle(Theme.textPrimary)
            Text(message)
                .font(.system(size: 24))
                .foregroundStyle(Theme.textSecondary)
                .multilineTextAlignment(.center)
                .padding(.horizontal, Theme.Spacing.xxl)
            Button(action: onRetry) {
                // Padded like the sheets' "Închide": the `.card` style
                // adds none, so the bare title touched the platter's edges.
                Text("Încearcă din nou")
                    .font(.system(size: 26, weight: .semibold))
                    .padding(.horizontal, Theme.Spacing.xl)
                    .padding(.vertical, Theme.Spacing.sm)
            }
            .buttonStyle(.card)
            .padding(.top, Theme.Spacing.md)
        }
    }
}

/// Brand mark — the official logo asset (pink rounded square with the
/// white fish from `logo_radio_crestin_com.svg`) plus the wordmark.
/// Sized to read clearly at 10ft viewing distance without competing
/// with what the screen shows.
struct BrandMark: View {
    var body: some View {
        HStack(spacing: 14) {
            Image("BrandMark")
                .resizable()
                .aspectRatio(contentMode: .fit)
                .frame(width: 60, height: 60)
            Text("Radio Creștin")
                .font(.system(size: 28, weight: .bold))
                .foregroundStyle(Theme.textPrimary)
        }
    }
}

extension View {
    /// Darker in the night hours: only the resting screens, never the
    /// screens the listener moves around in.
    func nightDimmed(by modes: NightModes) -> some View {
        modifier(NightDim(modes: modes))
    }

    /// The brand in the top left corner, where the main screen shows it:
    /// the resting screens keep it in its place, so they read as the app's.
    /// The maintenance notice follows it while there is one.
    func brandInCorner(isShown: Bool = true) -> some View {
        overlay(alignment: .topLeading) {
            BrandLine()
                .padding(.leading, HomeLayout.margin)
                .padding(.top, HomeLayout.topBarTop + 10)
                .opacity(isShown ? 1 : 0)
        }
    }

    /// One of the shapes that turn into each other between the Verse and
    /// the Banner (`PlayerScreen`); itself without a namespace.
    @ViewBuilder
    func matchedGlass(_ id: GlassID, in namespace: Namespace.ID?) -> some View {
        if let namespace {
            matchedGeometryEffect(id: id, in: namespace)
        } else {
            self
        }
    }
}

/// The brand, then the maintenance notice while the API is under
/// maintenance (`MaintenanceBanner`).
private struct BrandLine: View {
    @Environment(\.maintenanceNotice) private var notice

    var body: some View {
        HStack(spacing: Theme.Spacing.xl) {
            BrandMark()
                .accessibilityHidden(true)
            if let notice {
                MaintenanceBanner()
                    .transition(.opacity)
            }
        }
        // The brand's height: a notice of two lines stands around its
        // middle, and the brand stays where it is.
        .frame(height: 60)
        .animation(.easeInOut(duration: 0.25), value: notice)
    }
}

private struct NightDim: ViewModifier {
    @ObservedObject var modes: NightModes

    func body(content: Content) -> some View {
        content.overlay {
            Color.black.opacity(modes.isNightTime ? modes.nightDim : 0)
                .ignoresSafeArea()
                .allowsHitTesting(false)
                .animation(.easeInOut(duration: 2), value: modes.isNightTime)
                .animation(.easeInOut(duration: 0.4), value: modes.nightDim)
        }
    }
}

private extension Station {
    /// A playlist of YouTube clips, which Apple TV cannot play: its own
    /// screen opens them in the YouTube app. Everything else, videos and
    /// TV included, plays on the main screen.
    var showsFullScreen: Bool { hasOnlyUnplayableItems }
}
