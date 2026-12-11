import SwiftUI

/// The station page's controls: the buttons of the station it shows (the
/// station before it, play or pause, the station after it, the song's
/// like and dislike, its lyrics), a playlist's line and its item's
/// scrubber, and the corner's buttons on the brand's line ("Toate
/// posturile", the favorite, the playing screen, Settings), the songs or
/// the playlist, sharing, the fireplace and the sleep timer in the menu
/// that opens under Settings.
///
/// The corner is reached by Up from the topmost control, or Right past
/// the last button. Down from it comes back to play.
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
    /// "Toate posturile": back to the list, as the remote's Back.
    let onBack: () -> Void
    /// Changed when the screensaver ends: the control here that held the
    /// focus before takes it back (see `HomeView.refocus`).
    var refocus: UUID? = nil
    /// Changed when a card tuned a station in: play takes the focus.
    var playFocus: UUID? = nil
    /// One of the controls here took the focus.
    var onTookFocus: () -> Void = {}
    /// The page's focus scope, where play holds the default focus.
    let focusScope: Namespace.ID

    private typealias Control = HomeControl

    @State private var isSharing = false
    @State private var showsReviews = false
    @State private var showsList = false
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
    @ObservedObject private var rest = StationPageRest.shared

    var body: some View {
        let hero = appState.homeHero(in: shelves)
        ZStack(alignment: .topLeading) {
            if let hero, hero.station.kind == .playlist {
                // The line over the title: the playlist's items, to play
                // another one.
                HeroLineButton(
                    text: hero.station.cardSubtitle,
                    isFocusable: takesFocus
                ) { showsList = true }
                .focused($focused, equals: .playlist)
                .padding(.leading, HomeLayout.heroTextLeading)
                .padding(.top, HomeLayout.heroSubtitleTop)
            }
            if let hero, hasScrubber(hero.station) {
                VodScrubber(
                    position: player.vodPosition,
                    duration: player.vodDuration,
                    onSeek: player.seek(to:),
                    onPress: player.togglePlayPause
                )
                .focused($focused, equals: .scrubber)
                .disabled(!takesFocus)
                // From the lines' left edge, between them and the buttons.
                .frame(width: HomeLayout.heroLinesWidth, alignment: .leading)
                .padding(.leading, HomeLayout.heroTextLeading)
                .padding(.top, HomeLayout.scrubberTop)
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
            corner(hero: hero?.station)
        }
        // Resting, the page is the playing screen: its buttons go at once
        // and come back softly at a press (the user: "like it's on a normal
        // tv"). The brand, drawn after, stays.
        .opacity(rest.restsOnPage ? 0 : 1)
        .animation(rest.restsOnPage ? nil : .easeOut(duration: 0.25), value: rest.restsOnPage)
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
        #endif

        .frame(
            maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading
        )
        // The brand in its place, as on the list.
        .brandInCorner()
        .accessibilityHidden(!isActive || rest.restsOnPage)
        .onChange(of: focused) { _, control in
            focusMoved(to: control)
        }
        .onChange(of: refocus) { _, _ in
            refocusLastControl(hero: hero?.station)
        }
        .onChange(of: playFocus) { _, _ in
            if hero != nil { focusPlayAfterTuneIn() }
        }
        // The new station's buttons replace the old ones (a playlist adds
        // its progress bar above them): play takes the focus again.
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
            hasPlaylist: station?.kind == .playlist
        )
    }

    private var takesFocus: Bool { isActive && !isLocked }

    // MARK: - The top right corner

    /// "Toate posturile", the station's favorite, the screensaver now, then
    /// Settings, on the brand's line; the rest opens under Settings
    /// (`settings(firstRow:isFocusable:)`, `menu(rows:station:)`).
    private func corner(hero station: Station?) -> some View {
        // Up from the topmost control reaches the top line, on "Toate
        // posturile" (`focusMoved`).
        let reachable = takesFocus
        let rows = menuRows(for: station)
        return VStack(alignment: .trailing, spacing: CornerMenuLayout.gap) {
            HStack(alignment: .top, spacing: CircleControl.gap) {
                // Favorite, then "Toate posturile" right of it (the user:
                // "the all stations should be moved to the right of
                // favorite icon"), Settings, and last "Ascunde butoanele"
                // ("to the right of settings with a different icon, like an
                // x or hide"), drawn as just an x (the user: "the hide
                // buttons should be just an x").
                if let station {
                    let isFavorite = appState.isFavorite(station)
                    cornerButton(.favorite, isFavorite ? "heart.fill" : "heart",
                                 isFavorite ? "Favorit" : "Adaugă la favorite",
                                 tint: isFavorite ? Theme.primary : Theme.textPrimary,
                                 isFocusable: reachable) {
                        appState.toggleFavorite(station)
                    }
                }
                allStations(isFocusable: reachable)
                settings(firstRow: rows.first, isFocusable: reachable)
                if station != nil {
                    cornerButton(.rest, "xmark", "Ascunde butoanele",
                                 isFocusable: reachable) { onCommand(.restNow) }
                }
            }
            // In the layout under Settings, not drawn over the page from
            // it: the focus engine went by its rows' laid-out places, and
            // Down from one went to the page's buttons.
            if showsMenu, reachable {
                CornerMenuPanel { menu(rows: rows, station: station) }
                    .focusSection()
                    // Under Settings, right-aligned to it, past the button
                    // after it.
                    .padding(.trailing, station == nil
                             ? 0 : HomeLayout.cornerButtonSide + CircleControl.gap)
                    .transition(.cornerMenu)
            }
        }
        .animation(.cornerMenu, value: showsMenu)
        .padding(.trailing, HomeLayout.margin)
        .padding(.top, HomeLayout.topBarTop)
        .frame(maxWidth: .infinity, alignment: .topTrailing)
        // Across the screen: Up from anywhere under it lands here.
        .focusSection()
        // Over the page: the menu hangs over the station's lines.
        .zIndex(1)
    }

    // MARK: - Settings and its menu

    /// Whether the menu under Settings shows: opened, and the focus on
    /// Settings or in the menu.
    private var showsMenu: Bool {
        isMenuOpen && (focused == .settings || (focused?.isInMenu ?? false))
    }

    /// Settings: a press opens its menu under it, on its first row (the
    /// user: "melodii recente, distribuie, semineu, somn should be moved in
    /// a menu"; "opened on click not on hover"); "Toate setările" there
    /// opens all of them. Its name hides while the menu hangs under it.
    private func settings(firstRow: Control?, isFocusable: Bool) -> some View {
        CornerSlot(name: "Setări", isFocused: focused == .settings && !showsMenu) {
            CircleControl(
                icon: "gearshape",
                label: "Setări",
                isFocusable: isFocusable,
                size: HomeLayout.cornerButtonSide
            ) {
                openMenu(on: firstRow)
            }
            .focused($focused, equals: .settings)
            .onMoveCommand { direction in
                // Down: into the open menu, on its first row; else play.
                guard direction == .down else { return }
                if showsMenu, let firstRow { focused = firstRow } else { downToPlay(.down) }
            }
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
            rows += [.list, .share, .reviews]
            // A video's subtitles, when it has some.
            if !player.subtitles.options.isEmpty { rows.append(.subtitles) }
            // The words on the playing screen; a video rests into itself.
            if station.kind != .tv { rows.append(.lyrics) }
            // Its words are wrong: a report, when the song has some.
            if station.kind != .tv, LyricsToggle.shows(for: station) { rows.append(.reportLyrics) }
        }
        if fire.showsButton { rows.append(.fireplace) }
        // Its sound, while it burns.
        if fire.showsButton, fireplace.isOn { rows.append(.fireplaceSound) }
        if station != nil { rows.append(.sleep) }
        rows.append(.allSettings)
        return rows
    }

    @ViewBuilder
    private func menu(rows: [Control], station: Station?) -> some View {
        ForEach(rows, id: \.self) { row in
            menuRow(row, station: station)
                .focused($focused, equals: row)
                .onMoveCommand { menuMoved($0, from: row, rows: rows) }
                // Back: the menu closes, the focus on the corner's button
                // before Settings.
                // Back: the menu closes, the focus on Settings.
                .onExitCommand {
                    isMenuOpen = false
                    focused = .settings
                }
        }
    }

    @ViewBuilder
    private func menuRow(_ row: Control, station: Station?) -> some View {
        switch row {
        case .list:
            let isPlaylist = station?.kind == .playlist
            CornerMenuRow(icon: isPlaylist ? "list.bullet" : "music.note.list",
                          title: isPlaylist ? "Listă de redare" : "Melodii recente") {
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
        case .fireplaceSound:
            FireplaceSoundMenuRow(settings: fireplace)
        case .sleep:
            SleepMenuRow(nightModes: nightModes)
        default:
            CornerMenuRow(icon: "gearshape", title: "Toate setările", action: onOpenSettings)
        }
    }

    /// Inside the menu, the remote moves along its rows, one at a time
    /// (left to the focus engine, Down from a row hanging over the page
    /// went to the page's buttons under it): Up from the first row goes
    /// back to Settings, the menu still open, Down from the last goes to
    /// the station's buttons, Left leaves it for the corner's button
    /// before Settings and Right for "Ascunde butoanele" after it.
    private func menuMoved(_ direction: MoveCommandDirection, from row: Control, rows: [Control]) {
        guard let index = rows.firstIndex(of: row) else { return }
        switch direction {
        case .up:
            focused = index > 0 ? rows[index - 1] : .settings
        case .down where index < rows.count - 1:
            focused = rows[index + 1]
        case .down:
            downToPlay(.down)
        case .left:
            focused = beforeSettings
        case .right:
            focused = appState.homeHero(in: shelves) != nil ? .rest : row
        @unknown default:
            break
        }
    }

    /// "Toate posturile", between favorite and Settings, a round icon as
    /// the others, its name under it only while in focus (the user: "remove
    /// toate posturile label, make it just an icon there"): back to the
    /// list, as the remote's Back. Up from the page's topmost control lands
    /// on it (`focusMoved`).
    private func allStations(isFocusable: Bool) -> some View {
        cornerButton(.back, "square.grid.2x2", "Toate posturile",
                     isFocusable: isFocusable, action: onBack)
    }

    /// Down from the menu's last row: play.
    private func downToPlay(_ direction: MoveCommandDirection) {
        if direction == .down, appState.homeHero(in: shelves) != nil { focused = .play }
    }

    private func cornerButton(
        _ control: Control,
        _ symbol: String,
        _ name: String,
        tint: Color = Theme.textPrimary,
        isFocusable: Bool,
        action: @escaping () -> Void
    ) -> some View {
        CornerSlot(name: name, isFocused: focused == control) {
            CircleControl(
                icon: symbol,
                tint: tint,
                isSelected: tint == Theme.primary,
                label: name,
                isFocusable: isFocusable,
                size: HomeLayout.cornerButtonSide,
                action: action
            )
            .focused($focused, equals: control)
            .onMoveCommand { direction in
                // Down: back to playback.
                if direction == .down, appState.homeHero(in: shelves) != nil { focused = .play }
            }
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
        let play = HomeHeroText.playButton(
            kind: station.kind, playback: playback
        )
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
                    systemPause: HomeHeroText.playButtonPauses(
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
            // The song's, set apart from playback.
            let rating = songRatings.rating(of: station)
            control(.like, rating == .liked ? "hand.thumbsup.fill" : "hand.thumbsup",
                    "Apreciază", side: HomeLayout.heroSmallSide,
                    tint: rating == .liked ? Theme.primary : Theme.textPrimary) {
                songRatings.press(.liked, for: station)
            }
            .padding(.leading, HomeLayout.heroGroupGap - CircleControl.gap)
            control(.dislike, rating == .disliked ? "hand.thumbsdown.fill" : "hand.thumbsdown",
                    "Nu îmi place", side: HomeLayout.heroSmallSide,
                    tint: rating == .disliked ? Theme.primary : Theme.textPrimary) {
                songRatings.press(.disliked, for: station)
            }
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

    /// The station's last songs, or a playlist's items, in a sheet: the
    /// page stays the station that plays. The list fills the sheet, with
    /// no "Gata" under it: Back closes it.
    @ViewBuilder
    private func listSheet(for station: Station) -> some View {
        if station.kind == .playlist {
            let isCurrent = appState.currentStation?.id == station.id
            PlaylistItemsList(
                stationId: station.id,
                items: isCurrent ? player.playlistItems : (station.playlistItems ?? []),
                currentIndex: isCurrent ? player.playlistIndex : -1,
                isPlaying: isCurrent && player.wantsToPlay,
                visibleRows: 8.5,
                onPlay: { index in
                    if isCurrent { player.playItem(at: index) } else { onCommand(.playPause(station)) }
                    showsList = false
                },
                onPrevStation: {},
                onNextStation: {}
            )
            .frame(width: 900)
            .padding(Theme.Spacing.xxl)
        } else {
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
        switch control {
        case let control? where HomeControl.upLandsOnAllStations(from: lastControl, to: control):
            // Up from the page: "Toate posturile" first, whichever corner
            // button tvOS found above (the user: "when going up, focus on
            // toate posturile button").
            focused = .back
        case .some(let control):
            onTookFocus()
            lastControl = control
            PlayerFocus.shared.set(!control.isInCorner)
            focus.controlsTookFocus()
        case nil:
            break
        }
    }

    /// The corner's button before Settings, where the focus goes leaving
    /// the menu sideways or with Back: "Toate posturile".
    private var beforeSettings: Control { .back }
}

/// What takes focus at the top of the home screen (`HomeChrome`).
enum HomeControl: Hashable {
    case back, favorite, rest, settings
    /// The rows of the menu under Settings (`isInMenu`).
    case list, share, reviews, subtitles, lyrics, reportLyrics, fireplace, fireplaceSound, sleep, allSettings
    case previous, play, next, like, dislike
    /// A playlist item's progress, over the buttons.
    case scrubber
    /// A playlist's line over the title: its items.
    case playlist
    var isInCorner: Bool {
        [.back, .favorite, .settings, .rest].contains(self) || isInMenu
    }

    /// A row of the menu that opens under Settings.
    var isInMenu: Bool {
        [.list, .share, .reviews, .subtitles, .lyrics, .reportLyrics, .fireplace, .fireplaceSound,
         .sleep, .allSettings]
            .contains(self)
    }

    /// Whether a move from `last` to `next` came up from the page to the
    /// top line, which lands on "Toate posturile".
    static func upLandsOnAllStations(from last: HomeControl?, to next: HomeControl) -> Bool {
        guard let last, !last.isInCorner else { return false }
        return next.isInCorner && next != .back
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
        hasPlaylist: Bool = false
    ) -> HomeControl {
        guard hasButtons else { return .settings }
        switch last {
        case nil: return .play
        case .scrubber? where !hasScrubber: return .play
        case .playlist? where !hasPlaylist: return .play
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

/// A line of the hero that opens something, a playlist's items: at rest
/// the line itself, with a chevron that says it opens; in focus it stands
/// on a white capsule, as tvOS shows a focused text button.
private struct HeroLineButton: View {
    let text: String
    let isFocusable: Bool
    let action: () -> Void

    @FocusState private var isFocused: Bool

    /// Around the text in the capsule: the text stays in line with the
    /// hero's other lines.
    private static let inset: CGFloat = 18

    var body: some View {
        Button(action: action) {
            HStack(spacing: 10) {
                Text(text).lineLimit(1)
                Image(systemName: "chevron.right")
                    .font(.system(size: AmbientLayout.artistSize * 0.7, weight: .semibold))
            }
            .font(.system(size: AmbientLayout.artistSize))
            .foregroundStyle(isFocused ? Color.black : Theme.textSecondary)
            .padding(.horizontal, Self.inset)
            .frame(height: AmbientLayout.artistHeight + 14)
            .background(Capsule().fill(Color.white).opacity(isFocused ? 1 : 0))
            .shadow(color: .black.opacity(isFocused ? 0.35 : 0.6),
                    radius: isFocused ? 16 : 10, y: isFocused ? 8 : 2)
            .scaleEffect(isFocused ? 1.06 : 1, anchor: .leading)
        }
        .buttonStyle(PressesIn())
        .focused($isFocused)
        .disabled(!isFocusable)
        .padding(.leading, -Self.inset)
        .padding(.top, -7)
        .animation(.easeInOut(duration: 0.2), value: isFocused)
        .accessibilityHint("Deschide lista de redare")
    }

    /// No lift of the system's: the capsule says the focus.
    private struct PressesIn: ButtonStyle {
        func makeBody(configuration: Configuration) -> some View {
            configuration.label
                .scaleEffect(configuration.isPressed ? 0.97 : 1, anchor: .leading)
        }
    }
}

