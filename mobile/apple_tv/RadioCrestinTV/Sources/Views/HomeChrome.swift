import SwiftUI

/// What takes focus at the top of the home screen: the buttons of the
/// station the hero shows, the one that plays (the station before it,
/// play or pause, the station after it), and the full player and Settings
/// in the top right corner, on the line of the brand.
///
/// The corner is out of the focus's reach until a button asks for it: up
/// from any of them, or right from the last one. Within reach all the
/// time, a swipe up from a card that went on a little landed on Settings
/// instead of the play button. Left or down from the corner comes back.
///
/// The buttons are Now Playing's round ones, without words. The favorite
/// is on the cards (their menu), not here.
///
/// It is drawn over the page, not in it: the top of the page lies over
/// the scroller's upper edge, where tvOS gives focus to nothing (see
/// `HomeView`). It stays in its place with the player (`StaysBehindPage`),
/// and is out of the focus's reach once a row under the first one holds
/// focus and the hero has scrolled away.
///
/// ## Focus between it and the rows
///
/// tvOS moves focus only to what stands straight ahead, and gives focus
/// that enters a focus section to the control nearest the section's
/// middle (see `RowEndFocus`): the buttons, at the left, stand over the
/// first cards only, and a section around them would send every card to
/// the last button. So a strip that draws nothing lies between the
/// buttons and the rows, as wide as the screen, and passes on the focus
/// that reaches it: up to the play button, down to the card focus left
/// the row from.
struct HomeChrome: View {
    @ObservedObject var appState: AppState
    @ObservedObject var focus: HomeFocus
    @ObservedObject var top: HomeTop
    let shelves: [StationShelf]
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

    let onOpenSettings: () -> Void
    let onCommand: (HomeCommand) -> Void
    /// Changed when the screensaver ends: the control here that held the
    /// focus before takes it back (see `HomeView.refocus`).
    var refocus: UUID? = nil
    /// Changed when a card tuned a station in: play takes the focus.
    var playFocus: UUID? = nil
    /// The page's focus scope, where play holds the default focus.
    let focusScope: Namespace.ID
    /// Focus leaves the top downwards: a card of the first row takes it.
    let onLeave: () -> Void

    private typealias Control = HomeControl

    @State private var isSharing = false
    @State private var showsLyrics = false
    @State private var showsList = false

    @FocusState private var focused: Control?
    /// The corner is within the focus's reach: Right past the last button
    /// opened it.
    @State private var cornerReachable = false
    /// The last of the controls here to hold the focus.
    @State private var lastControl: Control?

    var body: some View {
        let hero = appState.homeHero(in: shelves)
        ZStack(alignment: .topLeading) {
            if let hero, hero.station.kind == .playlist {
                // The line under the title: the playlist's items, to play
                // another one.
                HeroLineButton(
                    text: hero.station.cardSubtitle,
                    isFocusable: takesFocus
                ) { showsList = true }
                .focused($focused, equals: .playlist)
                .padding(.leading, HomeLayout.heroTextLeading)
                .padding(.top, HomeLayout.heroSubtitleTop(
                    hasScrubber: hasScrubber(hero.station)
                ))
            }
            if let hero, hasScrubber(hero.station) {
                VodScrubber(
                    position: player.vodPosition,
                    duration: player.vodDuration,
                    onSeek: player.seek(by:),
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
                    .padding(.top, HomeLayout.heroControlsTop(
                        hasScrubber: hasScrubber(hero.station)
                    ))
            }
            corner(hero: hero?.station)
            bridge
        }
        .fullScreenCover(isPresented: $isSharing) {
            if let station = hero?.station {
                StationShareSheet(station: station, onDismiss: { isSharing = false })
                    .presentationBackground(.clear)
            }
        }

        .frame(
            maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading
        )
        // On the middle of the corner buttons' line.
        .brandInCorner()
        .opacity(isHidden ? 0 : 1)
        .accessibilityHidden(isOut)
        .animation(HomeTop.change, value: isHidden)
        .onChange(of: focused) { _, control in
            focusMoved(to: control, hasButtons: hero != nil)
        }
        .onChange(of: refocus) { _, _ in
            refocusLastControl(hero: hero?.station)
        }
        .onChange(of: playFocus) { _, _ in
            if hero != nil { focusPlayAfterTuneIn() }
        }
    }

    /// A card tuned a station in: play takes the focus, from wherever it
    /// was. From a row down the page the buttons are out of reach: they
    /// come back within it first (`HomeTop.controlsTookFocus`), and the
    /// page scrolls back to its top once play holds the focus.
    private func focusPlayAfterTuneIn() {
        guard !isLocked, !isWaiting else { return }
        let wasOut = isOut
        top.controlsTookFocus()
        Task { @MainActor in
            // Focusable first: the focus engine must see it.
            if wasOut { try? await Task.sleep(for: .milliseconds(50)) }
            focused = .play
        }
    }

    /// The screensaver ended over one of the controls here: it takes the
    /// focus back, or play if it is gone (see `HomeControl.restored`).
    /// The corner stays within reach meanwhile (`cornerReachable`).
    private func refocusLastControl(hero station: Station?) {
        guard !focus.isOnCard, takesFocus else { return }
        focused = HomeControl.restored(
            lastControl,
            hasButtons: station != nil,
            hasScrubber: station.map(hasScrubber) ?? false,
            hasPlaylist: station?.kind == .playlist,
            hasLyrics: station.map(LyricsButton.shows(for:)) ?? false
        )
    }

    /// At launch with no station to show, until a card has taken focus.
    /// With one, the page opens on its play button (`prefersDefaultFocus`).
    private var isWaiting: Bool {
        !focus.hasReachedCard && appState.homeHero(in: shelves) == nil
    }

    /// Not drawn: at launch, and with the page scrolled where it cannot
    /// leave the screen with the page (see `HomeScroll.isReported`).
    private var isHidden: Bool {
        isWaiting || (top.isPastFirstRow && !HomeScroll.isReported)
    }

    /// Out of the focus's reach: at launch, and while the page is
    /// scrolled and all this is off the screen with the hero.
    private var isOut: Bool {
        top.isPastFirstRow || isWaiting
    }

    private var takesFocus: Bool { !isOut && !isLocked }

    // MARK: - The top right corner

    /// The station's favorite, sharing, the screensaver now and the night
    /// modes, then Settings, on the brand's line.
    private func corner(hero station: Station?) -> some View {
        // Reached by going right past the last button, not by Up: the
        // corner turns focusable once `toCorner` asks for it (or with no
        // buttons, at once).
        let reachable = takesFocus && (station == nil || cornerReachable)
        return HStack(alignment: .top, spacing: CircleControl.gap) {
            if let station {
                let isPlaylist = station.kind == .playlist
                cornerButton(.list, isPlaylist ? "list.bullet" : "music.note.list",
                             isPlaylist ? "Listă de redare" : "Melodii recente",
                             isFocusable: reachable) { showsList = true }
                let isFavorite = appState.isFavorite(station)
                cornerButton(.favorite, isFavorite ? "heart.fill" : "heart",
                             isFavorite ? "Favorit" : "Adaugă la favorite",
                             tint: isFavorite ? Theme.primary : Theme.textPrimary,
                             isFocusable: reachable) {
                    appState.toggleFavorite(station)
                }
                cornerButton(.share, "square.and.arrow.up", "Distribuie",
                             isFocusable: reachable) { isSharing = true }
                cornerButton(.rest, "sparkles.tv", "Ecran de redare",
                             isFocusable: reachable) { onCommand(.restNow) }
            }
            CornerSlot(name: "Setări", isFocused: focused == .settings) {
                settingsMenu(isFocusable: reachable)
            }
        }
        .padding(.trailing, HomeLayout.margin)
        .padding(.top, HomeLayout.topBarTop)
        .frame(maxWidth: .infinity, alignment: .topTrailing)
        // Across the screen: Up from anywhere under it lands here.
        .focusSection()
    }

    /// Settings opens a menu first: the sleep timer and the darker screen
    /// at hand, all the settings last. Pink while a night mode is on.
    private func settingsMenu(isFocusable: Bool) -> some View {
        let nightOn = nightModes.sleepsAt != nil
        return Menu {
            Menu {
                ForEach(NightModes.sleepChoices, id: \.self) { delay in
                    Button {
                        nightModes.setSleep(after: delay)
                    } label: {
                        if nightModes.sleepDelay == delay {
                            Label(DelayLabel.text(delay), systemImage: "checkmark")
                        } else {
                            Text(DelayLabel.text(delay))
                        }
                    }
                }
            } label: {
                Label(sleepTitle, systemImage: "moon.zzz")
            }
            Divider()
            Button(action: onOpenSettings) {
                Label("Toate setările", systemImage: "gearshape")
            }
            // Closes the menu, as Back does.
            Button {} label: {
                Label("Înapoi", systemImage: "chevron.left")
            }
        } label: {
            Image(systemName: nightOn ? "gearshape.fill" : "gearshape")
                .font(.system(size: HomeLayout.cornerButtonSide * 0.375, weight: .bold))
                .foregroundStyle(nightOn ? Theme.primary : Color.primary)
                .frame(width: HomeLayout.cornerButtonSide * 0.65,
                       height: HomeLayout.cornerButtonSide * 0.65)
        }
        .menuStyle(.button)
        .circleButtonStyle()
        .buttonBorderShape(.circle)
        .frame(width: HomeLayout.cornerButtonSide, height: HomeLayout.cornerButtonSide)
        .disabled(!isFocusable)
        .focused($focused, equals: .settings)
        .accessibilityLabel("Setări")
        .onMoveCommand { direction in
            if direction == .down, appState.homeHero(in: shelves) != nil { focused = .play }
        }
    }

    private var sleepTitle: String {
        guard let sleepsAt = nightModes.sleepsAt else { return "Somn" }
        return "Somn · până la \(sleepsAt.formatted(date: .omitted, time: .shortened))"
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

    /// Right past the last button: the corner takes the focus.
    private func reachCorner() {
        cornerReachable = true
        Task { @MainActor in
            // Focusable first: the focus engine must see it.
            try? await Task.sleep(for: .milliseconds(30))
            focused = .list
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
            // Its place stays when the song has none: nothing moves.
            LyricsButton(
                station: station,
                heardClock: appState.heardClock,
                isPresented: $showsLyrics,
                size: HomeLayout.heroSmallSide
            )
            .disabled(!takesFocus)
            .focused($focused, equals: .lyrics)
            // Right of the last button: a swipe or a click there goes up
            // to the corner (`focusMoved`).
            Color.clear
                .frame(width: 160, height: HomeLayout.heroPlaySide)
                .contentShape(Rectangle())
                .focusable(takesFocus)
                .focused($focused, equals: .toCorner)
                .accessibilityHidden(true)
        }
        .onChange(of: showsLyrics) { _, shown in onCommand(.lyricsShown(shown)) }
        .sheet(isPresented: $showsList) { listSheet(for: station) }
        // The history of the station shown at launch, not tuned in yet:
        // only a tune-in fetched it.
        .task(id: station.slug) {
            await appState.loadSongHistoryIfNeeded(for: station.slug)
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
    }

    /// A button in its place on the line, without a name under it.
    private func slot<Content: View>(
        width: CGFloat = CircleControl.side,
        @ViewBuilder content: () -> Content
    ) -> some View {
        content().frame(width: width)
    }

    // MARK: - Between the buttons and the rows

    private var bridge: some View {
        Color.clear
            .frame(maxWidth: .infinity)
            .frame(height: HomeLayout.bridgeHeight)
            // From the corner too: down from it, the strip hands the focus
            // back to the buttons (`focusMoved`).
            .focusable(takesFocus)
            .focused($focused, equals: .bridge)
            .padding(.top, HomeLayout.bridgeTop)
            // Not a stop for VoiceOver: the buttons and the cards are.
            .accessibilityHidden(true)
    }

    private func focusMoved(to control: Control?, hasButtons: Bool) {
        switch control {
        case .bridge:
            if lastControl?.isInCorner == true {
                // Down from the corner: back to playback.
                focused = .play
            } else if focus.isOnCard {
                // Up from a card.
                focused = hasButtons ? .play : .settings
            } else {
                leave()
            }
        case .toCorner:
            if lastControl?.isInCorner == true {
                // Down from the corner: back to playback.
                focused = .play
            } else {
                reachCorner()
            }
        case .some(let control):
            lastControl = control
            PlayerFocus.shared.set(!control.isInCorner && control != .toCorner)
            if !control.isInCorner { cornerReachable = false }
            focus.controlsTookFocus()
            top.controlsTookFocus()
        case nil:
            break
        }
    }

    /// Down from a button: a card takes the focus.
    private func leave() {
        onLeave()
        Task {
            // Should no card take it, the strip must not keep a focus
            // nobody can see.
            try? await Task.sleep(for: .milliseconds(400))
            if focused == .bridge {
                focused = .play
            }
        }
    }
}

/// What takes focus at the top of the home screen (`HomeChrome`).
enum HomeControl: Hashable {
    case favorite, share, rest, settings
    case previous, play, next, like, dislike, lyrics, list
    /// A playlist item's progress, over the buttons.
    case scrubber
    /// A playlist's line under the title: its items.
    case playlist
    /// The strip between the buttons and the rows.
    case bridge
    /// Out of sight right of the last button: Right from there takes
    /// the focus up to the corner.
    case toCorner

    var isInCorner: Bool {
        [.list, .favorite, .share, .rest, .settings].contains(self)
    }

    /// The control that takes the focus back once the screensaver ends:
    /// the one that held it last, or play when that one has gone in the
    /// meantime (the playlist item's progress, the next song's lyrics),
    /// or Settings when the top has no buttons.
    static func restored(
        _ last: HomeControl?,
        hasButtons: Bool,
        hasScrubber: Bool,
        hasPlaylist: Bool = false,
        hasLyrics: Bool
    ) -> HomeControl {
        guard hasButtons else { return .settings }
        switch last {
        case nil, .bridge?, .toCorner?: return .play
        case .scrubber? where !hasScrubber: return .play
        case .playlist? where !hasPlaylist: return .play
        case .lyrics? where !hasLyrics: return .play
        case let last?: return last
        }
    }
}

/// A button of the top right corner, its name under it while it is
/// selected. The name hangs under the button without widening it, so
/// the buttons stand at their usual spacing.
private struct CornerSlot<Content: View>: View {
    let name: String
    let isFocused: Bool
    @ViewBuilder let content: Content

    var body: some View {
        content
            .overlay(alignment: .top) {
                // Only the selected one's: nothing moves.
                Text(name)
                    .font(.system(size: 20, weight: .semibold))
                    .foregroundStyle(Theme.textPrimary)
                    .shadow(color: .black.opacity(0.6), radius: 6)
                    .lineLimit(1)
                    .fixedSize()
                    .offset(y: HomeLayout.cornerButtonSide + 18)
                    .opacity(isFocused ? 1 : 0)
                    .accessibilityHidden(true)
                    .allowsHitTesting(false)
            }
            .animation(.easeInOut(duration: 0.2), value: isFocused)
    }
}

/// The station's last songs in a sheet, older ones coming in as the
/// listener moves down. A song's YouTube search opens in a sheet over it,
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
            YouTubeSearchSheet(song: song, onDismiss: { songOnYouTube = nil },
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
                    .font(.system(size: HomeHero.songSize * 0.7, weight: .semibold))
            }
            .font(.system(size: HomeHero.songSize))
            .foregroundStyle(isFocused ? Color.black : Theme.textSecondary)
            .padding(.horizontal, Self.inset)
            .frame(height: HomeHero.songHeight + 14)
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
