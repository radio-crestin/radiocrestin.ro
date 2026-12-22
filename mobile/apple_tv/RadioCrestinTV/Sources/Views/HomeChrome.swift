import SwiftUI

/// The station page's controls, all on the band's line (the user: "move
/// the favorite to the bottom, remove the all stations and the x button,
/// move settings also in the bottom section"): the station before it, play
/// or pause, the station after it; the song's like and dislike; the
/// station's favorite and Settings, whose menu opens above it (the songs or
/// the playlist, sharing, reviews, lyrics, the fireplace, the sleep timer,
/// all the settings). A playlist item's scrubber stands in the artist's
/// line; a playlist's items open by themselves when its card is pressed.
/// Back goes to the list.
///
/// It takes focus only while the station page shows (`isActive`); under
/// it the list keeps its own (see `HomeView`).
struct HomeChrome: View {
    @ObservedObject var appState: AppState
    @ObservedObject var focus: HomeFocus
    let shelves: [StationShelf]
    /// The station page shows: its controls take focus.
    var isActive = true
    /// True while a favorite is being moved along its row (see
    /// `FavoriteMove`): nothing here takes focus meanwhile, so up from
    /// the card being moved leaves it where it is.
    var isLocked = false

    /// The player of the station on top, for a playlist's items.
    @ObservedObject var player: AudioPlayer
    /// The song's like and dislike.
    @ObservedObject var songRatings: SongRatings
    /// The night modes, in the Settings button's menu.
    @ObservedObject var nightModes: NightModes
    /// "Versuri pe ecranul de redare", which the lyrics button turns on
    /// and off.
    @ObservedObject var ambient: AmbientSettings
    /// The fireplace: its corner button shows unless Settings hide it or
    /// the station is a video (`Fireplace.showsButton`).
    @ObservedObject private var fireplace = Fireplace.shared.settings
    @ObservedObject private var fire = Fireplace.shared

    let onOpenSettings: () -> Void
    let onCommand: (HomeCommand) -> Void
    /// Changed when the screensaver ends: the control here that held the
    /// focus before takes it back (see `HomeView.refocus`).
    var refocus: UUID? = nil
    /// Changed when a card tuned a station in: play takes the focus.
    var playFocus: UUID? = nil
    /// Changed when a playlist's items should take the focus: its card was
    /// pressed, or a playlist of YouTube clips' play.
    var itemsFocus: UUID? = nil
    /// One of the controls here took the focus.
    var onTookFocus: () -> Void = {}
    /// The page's focus scope, where play holds the default focus.
    let focusScope: Namespace.ID

    private typealias Control = HomeControl

    @State private var isSharing = false
    @State private var showsReviews = false
    /// The station's recent songs, in a sheet.
    @State private var showsList = false
    /// Gives the focus to the playlist's row (`PlaylistShelf.refocus`).
    @State private var shelfFocus = 0
    @State private var youTubeStatus: YouTubeOpenStatus?
    /// The song whose wrong lyrics the listener reports, from the menu.
    @State private var reportedSong: LyricsReportSong?

    @FocusState private var focused: Control?
    /// The last of the controls here to hold the focus.
    @State private var lastControl: Control?
    /// Until when a tune-in keeps play in focus while the page settles.
    @State private var seatsPlayUntil: Date?
    /// The menu under Settings is open: a press on Settings opened it (the
    /// user: "the quick settings menu should be opened on click not on
    /// hover"). It closes as the focus leaves Settings and the menu.
    @State private var isMenuOpen = false
    /// Where Settings stands: its menu opens above it.
    @State private var settingsFrame: CGRect = .zero
    @ObservedObject private var screen = PlayerScreenModel.shared

    var body: some View {
        let hero = appState.homeHero(in: shelves)
        ZStack(alignment: .topLeading) {
            if let hero, hero.station.kind == .playlist, isActive {
                shelf(for: hero.station)
                    // Its items kept in step with the server while they show.
                    .onAppear { player.playlistPageOpened() }
                    .onDisappear { player.playlistPageClosed() }
                    .padding(.leading, AmbientLayout.sideInset)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .frame(height: HomeLayout.shelfBottom, alignment: .bottom)
            }
            if let hero, hasScrubber(hero.station) {
                // In the artist's line, a playlist item having none: the
                // band stands as high as a radio's (the user: "make sure
                // that the media control height is the same like the
                // others").
                VodScrubber(
                    position: player.vodPosition,
                    duration: player.vodDuration,
                    isInline: true,
                    onSeek: player.seek(to:),
                    onPress: player.togglePlayPause
                )
                .focused($focused, equals: .scrubber)
                .disabled(!takesFocus)
                .frame(width: HomeLayout.heroLinesWidth, height: AmbientLayout.artistHeight,
                       alignment: .leading)
                .padding(.leading, HomeLayout.heroTextLeading)
                .padding(.top, HomeLayout.heroSubtitleTop)
            }
            if let hero {
                buttons(for: hero.station)
                    .padding(.leading, HomeLayout.heroTextLeading)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    // Down from anywhere in the corner lands on them. The
                    // section is their line only: over the whole room above
                    // them it kept Up from reaching the scrubber.
                    .focusSection()
                    .padding(.top, HomeLayout.heroControlsTop)
            }
            if let station = hero?.station, showsMenu, takesFocus {
                settingsMenu(station: station)
            }
        }
        .coordinateSpace(.named(Self.space))
        .animation(.cornerMenu, value: showsMenu)
        // The Banner's: they go as the screen rests, and come back at a
        // press, as `PlayerScreenMotion` moves the screen.
        .opacity(screen.isResting ? 0 : 1)
        .fullScreenCover(isPresented: $isSharing) {
            if let station = hero?.station {
                StationShareSheet(station: station, onDismiss: { isSharing = false })
                    .presentationBackground(.clear)
            }
        }
        .stationReviewsCover(isPresented: $showsReviews, station: hero?.station)
        .fullScreenCover(item: $reportedSong) { song in
            LyricsReportSheet(song: song, onDismiss: { reportedSong = nil })
                .presentationBackground(.clear)
        }
        #if DEBUG
        .task(id: hero?.station.songId) {
            if DebugLaunch.reportLyrics != nil, let station = hero?.station,
               LyricsToggle.shows(for: station) {
                reportedSong = LyricsReportSong(station: station)
            }
        }
        .task(id: isActive && !screen.isResting) {
            guard DebugLaunch.opensSettingsMenu, isActive, !screen.isResting,
                  let station = hero?.station else { return }
            // Past the wake's own focus on play (`settling`).
            try? await Task.sleep(for: .seconds(2))
            // As a press does: Settings in focus first, its menu then.
            focused = .settings
            try? await Task.sleep(for: .milliseconds(300))
            openMenu(on: menuRows(for: station).first)
        }
        #endif

        .frame(
            maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading
        )
        .accessibilityHidden(!isActive || screen.isResting)
        .onChange(of: focused) { _, control in
            focusMoved(to: control)
        }
        .onChange(of: refocus) { _, _ in
            refocusLastControl(hero: hero?.station)
        }
        .onChange(of: playFocus) { _, _ in
            if hero != nil { focusPlayAfterTuneIn() }
        }
        // Another station: the songs were the last one's.
        .onChange(of: hero?.station.id) { _, _ in
            showsList = false
            youTubeStatus = nil
        }
        .onChange(of: itemsFocus) { _, _ in
            Task { @MainActor in
                // Past the tune-in's own seating of play (`settling`).
                try? await Task.sleep(for: .milliseconds(600))
                seatsPlayUntil = nil
                shelfFocus += 1
            }
        }
        // The new station's buttons replace the old ones (a playlist's item
        // adds its progress): play takes the focus again.
        .onChange(of: hero.map { "\($0.station.id)/\(hasScrubber($0.station))" }) { _, _ in
            seatPlayIfSettling()
        }
    }

    /// The station page opened, from a card or the list's "Se aude acum":
    /// play takes the focus, and keeps it while the page fades in and the
    /// station's own buttons come (the user: "when starting a station and
    /// going to the station page, focus on the play/pause button
    /// directly").
    private func focusPlayAfterTuneIn() {
        guard !isLocked else { return }
        seatsPlayUntil = .now.addingTimeInterval(Self.settling)
        // Asked in the update that shows the page, not a moment later: on
        // an Apple TV 4K busy tuning the station in, that moment lasted
        // 1.4 s. The card pressed keeps the focus until play takes it
        // (`HomeView.openStationPage`), so it goes from the card straight
        // to play.
        focused = .play
        Task { @MainActor in
            try? await Task.sleep(for: .milliseconds(60))
            seatPlayIfSettling()
            // Once more after the fade, should the focus have slipped.
            try? await Task.sleep(for: .milliseconds(400))
            seatPlayIfSettling()
        }
    }

    /// How long after a tune-in the page may still change under the focus.
    private static let settling: TimeInterval = 1.5

    private func seatPlayIfSettling() {
        guard let until = seatsPlayUntil, Date.now < until, !isLocked,
              focused != .play else { return }
        focused = .play
    }

    /// The screensaver ended over one of the controls here: it takes the
    /// focus back, or play if it is gone (see `HomeControl.restored`).
    private func refocusLastControl(hero station: Station?) {
        guard !focus.isOnCard, takesFocus else { return }
        focused = HomeControl.restored(
            lastControl,
            hasButtons: station != nil,
            hasScrubber: station.map(hasScrubber) ?? false,
            hasRatings: showsSongRatings(for: station)
        )
    }

    private var takesFocus: Bool { isActive && !isLocked }

    // MARK: - Settings' menu

    private static let space = "chrome"

    /// Above Settings, its first row nearest to it, as it grows out of it.
    /// In the layout, not drawn over the page from Settings: the focus
    /// engine goes by the rows' laid-out places.
    private func settingsMenu(station: Station) -> some View {
        let rows = menuRows(for: station)
        return CornerMenuPanel { menu(rows: rows, station: station) }
            .focusSection()
            .transition(.menuAbove)
            .padding(.leading, settingsFrame.minX)
            .padding(.bottom, AmbientLayout.screenHeight - settingsFrame.minY + CornerMenuLayout.gap)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .bottomLeading)
            .zIndex(1)
    }

    // MARK: - Settings and its menu

    /// Whether the menu under Settings shows: opened, and the focus on
    /// Settings or in the menu.
    private var showsMenu: Bool {
        isMenuOpen && (focused == .settings || (focused?.isInMenu ?? false))
    }

    /// Settings: a press opens its menu above it, on its first row (the
    /// user: "melodii recente, distribuie, semineu, somn should be moved in
    /// a menu"; "opened on click not on hover"); "Toate setările" there
    /// opens all of them. Its name hides while the menu shows.
    private func settings(for station: Station) -> some View {
        let firstRow = menuRows(for: station).first
        return CircleControl(
            icon: "gearshape",
            label: "Setări",
            isFocusable: takesFocus,
            size: HomeLayout.heroSmallSide
        ) {
            openMenu(on: firstRow)
        }
        .focused($focused, equals: .settings)
        .focusedName("Setări", isFocused: focused == .settings && !showsMenu,
                     side: HomeLayout.heroSmallSide)
        .onGeometryChange(for: CGRect.self, of: { $0.frame(in: .named(Self.space)) }) {
            settingsFrame = $0
        }
        .onMoveCommand { direction in
            // Up: into the open menu, on its first row.
            if direction == .up, showsMenu, let firstRow { focused = firstRow }
        }
    }

    /// The station's favorite.
    private func favorite(_ station: Station) -> some View {
        let isFavorite = appState.isFavorite(station)
        return control(.favorite, isFavorite ? "heart.fill" : "heart",
                       isFavorite ? "Favorit" : "Adaugă la favorite",
                       side: HomeLayout.heroSmallSide,
                       tint: isFavorite ? Theme.primary : Theme.textPrimary) {
            appState.toggleFavorite(station)
        }
    }

    /// The menu opens, the focus on its first row once it is laid out; a
    /// press while it is open closes it.
    private func openMenu(on firstRow: Control?) {
        guard !showsMenu else {
            isMenuOpen = false
            return
        }
        isMenuOpen = true
        guard let firstRow else { return }
        Task { @MainActor in
            if isMenuOpen { focused = firstRow }
        }
    }

    /// The menu's rows, top to bottom: the songs (or the playlist), sharing,
    /// the station's reviews, the words on the playing screen, the fireplace when it can show, the
    /// sleep timer, all the settings.
    private func menuRows(for station: Station?) -> [Control] {
        var rows: [Control] = []
        if let station {
            // The recent songs, the reviews and a lyrics report need the
            // API: none under maintenance. A playlist's items stand over
            // the band (`PlaylistShelf`).
            let hasAPI = appState.maintenance == nil
            if station.kind != .playlist, hasAPI { rows.append(.list) }
            rows.append(.share)
            if hasAPI { rows.append(.reviews) }
            // A video's subtitles, when it has some.
            if !player.subtitles.options.isEmpty { rows.append(.subtitles) }
            // The words on the playing screen; a video rests into itself,
            // and YouTube clips have none.
            if station.kind != .tv, !station.hasOnlyUnplayableItems { rows.append(.lyrics) }
            // Its words are wrong: a report, when the song has some.
            if hasAPI, station.kind != .tv, LyricsToggle.shows(for: station) {
                rows.append(.reportLyrics)
            }
        }
        if fire.showsButton { rows.append(.fireplace) }
        if station != nil { rows.append(.sleep) }
        rows.append(.allSettings)
        // Last, as tvOS's own sheets end (the user: "in the settings, the
        // last option should be to close it").
        rows.append(.closeMenu)
        return rows
    }

    /// Bottom to top from Settings: the first row stands nearest to it.
    @ViewBuilder
    private func menu(rows: [Control], station: Station?) -> some View {
        ForEach(rows.reversed(), id: \.self) { row in
            menuRow(row, station: station)
                .focused($focused, equals: row)
                .onMoveCommand { menuMoved($0, from: row, rows: rows) }
                // Back: the menu closes, the focus on Settings.
                .onExitCommand(perform: closeMenu)
        }
    }

    @ViewBuilder
    private func menuRow(_ row: Control, station: Station?) -> some View {
        switch row {
        case .list:
            CornerMenuRow(icon: "music.note.list", title: "Melodii recente") {
                showsList = true
            }
        case .share:
            CornerMenuRow(icon: "square.and.arrow.up", title: "Distribuie") {
                isSharing = true
            }
        case .reviews:
            if let station {
                StationReviewsMenuRow(station: station) { showsReviews = true }
            }
        case .subtitles:
            SubtitlesMenuRow(subtitles: player.subtitles)
        case .lyrics:
            LyricsMenuRow(settings: ambient)
        case .reportLyrics:
            CornerMenuRow(icon: "exclamationmark.bubble", title: "Raportează versurile") {
                reportedSong = station.map(LyricsReportSong.init(station:))
            }
        case .fireplace:
            FireplaceMenuRow(settings: fireplace)
        case .sleep:
            SleepMenuRow(nightModes: nightModes)
        case .allSettings:
            CornerMenuRow(icon: "gearshape", title: "Toate setările", action: onOpenSettings)
        case .closeMenu:
            CornerMenuRow(icon: "checkmark", title: "Gata", action: closeMenu)
        default:
            EmptyView()
        }
    }

    /// The menu closes, the focus back on Settings.
    private func closeMenu() {
        isMenuOpen = false
        focused = .settings
    }

    /// Inside the menu, the remote moves along its rows, one at a time (left
    /// to the focus engine, a row over the page's lines went to them): Down
    /// from the first row goes back to Settings and closes it (the user:
    /// "when going out of it, close it automatically"), Up goes on to the
    /// next row, Left leaves it for the favorite.
    private func menuMoved(_ direction: MoveCommandDirection, from row: Control, rows: [Control]) {
        guard let index = rows.firstIndex(of: row) else { return }
        switch direction {
        case .down where index > 0:
            focused = rows[index - 1]
        case .down:
            closeMenu()
        case .up where index < rows.count - 1:
            focused = rows[index + 1]
        case .left:
            focused = .favorite
        default:
            focused = row
        }
    }

    // MARK: - The hero's buttons

    /// The station before, play, the station after, as on Now Playing
    /// and on any player.
    private func buttons(for station: Station) -> some View {
        let playback = StationCard.Playback(
            isCurrent: appState.currentStation?.id == station.id,
            isPaused: appState.isPlaybackPaused
        )
        let picksClip = station.hasOnlyUnplayableItems
        let play = picksClip
            ? "Alege un clip" : HomeHeroText.playButton(kind: station.kind, playback: playback)
        // Centred on one line: the play button is the larger one.
        return HStack(alignment: .center, spacing: CircleControl.gap) {
            slot(width: HomeLayout.heroButtonSide) {
                control(.previous, "backward.fill", "Postul anterior") {
                    onCommand(.skip(from: station, by: -1))
                }
            }
            slot(width: HomeLayout.heroPlaySide) {
                CircleControl(
                    icon: "play.fill",
                    isPrimary: true,
                    systemPause: !picksClip && HomeHeroText.playButtonPauses(
                        kind: station.kind, playback: playback
                    ),
                    label: play,
                    isFocusable: takesFocus,
                    size: HomeLayout.heroPlaySide
                ) {
                    onCommand(.playPause(station))
                }
                .focused($focused, equals: .play)
                .focusedName(play, isFocused: focused == .play, side: HomeLayout.heroPlaySide)
                // The page opens on the station that plays, not the rows.
                .prefersDefaultFocus(true, in: focusScope)
            }
            slot(width: HomeLayout.heroButtonSide) {
                control(.next, "forward.fill", "Postul următor") {
                    onCommand(.skip(from: station, by: 1))
                }
            }
            // The song's, set apart from playback. Not under maintenance:
            // the API takes no review then.
            if showsSongRatings(for: station) {
                let rating = songRatings.rating(of: station)
                control(.like, rating == .liked ? "hand.thumbsup.fill" : "hand.thumbsup",
                        "Îmi place", side: HomeLayout.heroSmallSide,
                        tint: rating == .liked ? Theme.primary : Theme.textPrimary) {
                    songRatings.press(.liked, for: station)
                }
                .padding(.leading, HomeLayout.heroGroupGap - CircleControl.gap)
                control(.dislike, rating == .disliked ? "hand.thumbsdown.fill" : "hand.thumbsdown",
                        "Nu-mi place", side: HomeLayout.heroSmallSide,
                        tint: rating == .disliked ? Theme.primary : Theme.textPrimary) {
                    songRatings.press(.disliked, for: station)
                }
            }
            // The station's, set apart from the song's.
            favorite(station)
                .padding(.leading, HomeLayout.heroGroupGap - CircleControl.gap)
            settings(for: station)
        }
        .sheet(isPresented: $showsList) { listSheet(for: station) }
        // The history of the station shown at launch, not tuned in yet:
        // only a tune-in fetched it.
        .task(id: station.slug) {
            await appState.loadSongHistoryIfNeeded(for: station.slug)
        }
        // The words of the song heard, ready for the playing screen.
        .task(id: station.songId) {
            await LyricsToggle.preload(for: station)
        }
    }

    // MARK: - Recent songs, a playlist's items

    /// The station's last songs, in a sheet: the page stays the station
    /// that plays. The list fills the sheet, with no "Gata" under it: Back
    /// closes it.
    private func listSheet(for station: Station) -> some View {
        RecentSongsSheet(
            station: station,
            songHistory: appState.songHistory,
            heardNow: appState.heardClock.heardNow(at:),
            onAppear: {
                Task { await appState.loadSongHistoryIfNeeded(for: station.slug) }
            },
            onNearEnd: {
                Task { await appState.loadOlderSongHistory(for: station.slug) }
            }
        )
    }

    /// A playlist's items over the band: its own, played here, or a
    /// playlist of YouTube clips, opened in the YouTube app.
    @ViewBuilder
    private func shelf(for station: Station) -> some View {
        let isCurrent = appState.currentStation?.id == station.id
        if station.hasOnlyUnplayableItems {
            let clips = (station.playlistItems ?? []).filter(\.isYouTube)
            PlaylistShelf(
                heading: "Clipuri",
                items: clips,
                currentIndex: -1,
                isPlaying: false,
                isFocusable: takesFocus,
                status: youTubeStatus,
                refocus: shelfFocus,
                onHoldsFocus: shelfHoldsFocus
            ) { openInYouTube(clips[$0]) }
        } else {
            PlaylistShelf(
                heading: "Playlist",
                items: isCurrent ? player.playlistItems : station.playableItems,
                currentIndex: isCurrent ? player.playlistIndex : -1,
                isPlaying: isCurrent && player.wantsToPlay,
                isFocusable: takesFocus,
                refocus: shelfFocus,
                onHoldsFocus: shelfHoldsFocus
            ) { index in
                if isCurrent { player.playItem(at: index) } else { onCommand(.playPause(station)) }
            }
        }
    }

    /// The row holds the focus: the page does, and the screen rests after
    /// the listener's own delay there, not `RestDelay.soon`, while they
    /// pick.
    private func shelfHoldsFocus(_ holds: Bool) {
        guard holds else { return }
        isMenuOpen = false
        onTookFocus()
        PlayerFocus.shared.set(false)
        focus.controlsTookFocus()
    }

    private func openInYouTube(_ item: PlaylistItem) {
        youTubeStatus = .opening
        Task {
            let opened = await YouTubeLink.open(item)
            youTubeStatus = opened ? nil : .failed
        }
    }

    /// The playing item of a playlist has a length to move through.
    private func hasScrubber(_ station: Station) -> Bool {
        HomeHeroText.hasScrubber(
            station,
            isCurrent: appState.currentStation?.id == station.id,
            playsItem: player.currentPlaylistItem != nil
        )
    }

    private func control(
        _ control: Control,
        _ symbol: String,
        _ name: String,
        side: CGFloat = HomeLayout.heroButtonSide,
        tint: Color = Theme.textPrimary,
        action: @escaping () -> Void
    ) -> some View {
        CircleControl(
            icon: symbol,
            tint: tint,
            isSelected: tint == Theme.primary,
            label: name,
            isFocusable: takesFocus,
            size: side,
            action: action
        )
        .focused($focused, equals: control)
        .focusedName(name, isFocused: focused == control, side: side)
    }

    /// A button in its place on the line, without a name under it.
    private func slot<Content: View>(
        width: CGFloat = CircleControl.side,
        @ViewBuilder content: () -> Content
    ) -> some View {
        content().frame(width: width)
    }

    // MARK: - Focus

    private func focusMoved(to control: Control?) {
        // Out of Settings and its menu, the menu closes.
        if control != .settings, !(control?.isInMenu ?? false) { isMenuOpen = false }
        guard let control else { return }
        onTookFocus()
        lastControl = control
        // In Settings' menu the listener reads: the screen rests after
        // their own delay there.
        PlayerFocus.shared.set(!control.isInMenu)
        focus.controlsTookFocus()
    }

    /// The song's like and dislike: not while the API is under
    /// maintenance, nor for YouTube clips, which have no song.
    private func showsSongRatings(for station: Station?) -> Bool {
        appState.maintenance == nil && station?.hasOnlyUnplayableItems != true
    }
}

/// What takes focus at the top of the home screen (`HomeChrome`).
enum HomeControl: Hashable {
    case favorite, settings
    /// The rows of the menu under Settings (`isInMenu`).
    case list, share, reviews, subtitles, lyrics, reportLyrics, fireplace, sleep, allSettings, closeMenu
    case previous, play, next, like, dislike
    /// A playlist item's progress, in the artist's line.
    case scrubber
    /// A row of the menu that opens above Settings.
    var isInMenu: Bool {
        [.list, .share, .reviews, .subtitles, .lyrics, .reportLyrics, .fireplace,
         .sleep, .allSettings, .closeMenu]
            .contains(self)
    }

    /// The control that takes the focus back once the screensaver ends:
    /// the one that held it last, or play when that one has gone in the
    /// meantime (the playlist item's progress, the next song's lyrics),
    /// or Settings when the top has no buttons. A row of Settings' menu
    /// gives it to Settings: the menu opens again as it takes it.
    static func restored(
        _ last: HomeControl?,
        hasButtons: Bool,
        hasScrubber: Bool,
        hasRatings: Bool = true
    ) -> HomeControl {
        guard hasButtons else { return .settings }
        switch last {
        case nil: return .play
        case .like? where !hasRatings, .dislike? where !hasRatings: return .play
        case .scrubber? where !hasScrubber: return .play
        case let last? where last.isInMenu: return .settings
        case let last?: return last
        }
    }
}

/// A button of the top right corner, its name under it while it is
/// selected. The name hangs under the button without widening it, so
/// the buttons stand at their usual spacing.
struct CornerSlot<Content: View>: View {
    let name: String
    let isFocused: Bool
    @ViewBuilder let content: Content

    var body: some View {
        content.focusedName(name, isFocused: isFocused, side: HomeLayout.cornerButtonSide)
    }
}

extension View {
    /// The button's name under it while it holds the focus (the user:
    /// "display also the label for the selected media control buttons").
    /// Only the selected one's: nothing moves.
    func focusedName(_ name: String, isFocused: Bool, side: CGFloat) -> some View {
        overlay(alignment: .top) {
            Text(name)
                .font(.system(size: 20, weight: .semibold))
                .foregroundStyle(Theme.textPrimary)
                .shadow(color: .black.opacity(0.6), radius: 6)
                .lineLimit(1)
                .fixedSize()
                // Under the focused button's lift.
                .offset(y: side * 1.1 + 12)
                .opacity(isFocused ? 1 : 0)
                .accessibilityHidden(true)
                .allowsHitTesting(false)
        }
        .animation(.easeInOut(duration: 0.2), value: isFocused)
    }
}

/// The station's last songs in a sheet, older ones coming in as the
/// listener moves down. A song's YouTube code opens in a sheet over it,
/// and closing that one comes back to the list.
private struct RecentSongsSheet: View {
    let station: Station
    /// Observed here: older songs come in while the sheet is open.
    @ObservedObject var songHistory: SongHistoryStore
    let heardNow: (Date) -> Date
    /// Fetches the history again when it is old, before the listener
    /// moves down it: the older songs then run on from it.
    let onAppear: () -> Void
    /// Asks for older songs (`AppState.loadOlderSongHistory(for:)`).
    let onNearEnd: () -> Void

    @State private var songOnYouTube: SongEntry?

    /// The songs before the one shown on the main screen, which the
    /// history lists first once it has it.
    private var entries: [SongEntry] {
        SongTimeline.before(
            shownTitle: station.songTitle,
            artist: station.songArtist,
            in: songHistory.entries(for: station.slug)
        )
    }

    var body: some View {
        let entries = entries
        let isLoadingMore = songHistory.isLoadingOlder(for: station.slug)
        Group {
            if entries.isEmpty && !isLoadingMore {
                noSongs
            } else {
                RecentSongsList(
                    entries: entries,
                    heardNow: heardNow,
                    onOpen: { songOnYouTube = $0 },
                    visibleRows: 8.5,
                    isLoadingMore: isLoadingMore,
                    onNearEnd: onNearEnd
                )
            }
        }
        .frame(width: 900, alignment: .leading)
        .onAppear {
            onAppear()
            loadOlderWhileEmpty()
        }
        .onChange(of: songHistory.hasOlder(for: station.slug)) { loadOlderWhileEmpty() }
        .padding(Theme.Spacing.xxl)
        .sheet(item: $songOnYouTube) { song in
            SongOnYouTubeSheet(song: song, onDismiss: { songOnYouTube = nil },
                               fillsScreen: false)
        }
    }

    /// Under the list's heading, where its rows would start.
    private var noSongs: some View {
        VStack(alignment: .leading, spacing: Theme.Spacing.md) {
            Text("Melodii recente")
                .font(.system(size: 22, weight: .bold))
                .foregroundStyle(Theme.textSecondary)
                .accessibilityAddTraits(.isHeader)
            Text("Nu sunt date disponibile")
                .font(.system(size: 28))
                .foregroundStyle(Theme.textPrimary)
        }
        // Something to hold the focus, so Back closes the sheet.
        .focusable()
    }

    /// With no song in the last hour, the older hours are looked through
    /// at once: there is no row to move down to.
    private func loadOlderWhileEmpty() {
        if entries.isEmpty { onNearEnd() }
    }
}
