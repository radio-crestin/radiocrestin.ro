import SwiftUI

/// The station page's controls: the buttons of the station it shows (the
/// station before it, play or pause, the station after it, the song's
/// like and dislike, its lyrics), a playlist's line and its item's
/// scrubber, and the corner's buttons (the songs or the playlist, the
/// favorite, sharing, the playing screen, the fireplace, the sleep timer,
/// Settings) on the brand's line.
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
    /// The fireplace's corner button shows once Settings turned it on.
    @ObservedObject private var fireplace = Fireplace.shared.settings

    let onOpenSettings: () -> Void
    let onCommand: (HomeCommand) -> Void
    /// "Toate posturile": back to the list, as the remote's Back.
    let onBack: () -> Void
    /// Changed when the screensaver ends: the control here that held the
    /// focus before takes it back (see `HomeView.refocus`).
    var refocus: UUID? = nil
    /// Changed when a card tuned a station in: play takes the focus.
    var playFocus: UUID? = nil
    /// The page's focus scope, where play holds the default focus.
    let focusScope: Namespace.ID

    private typealias Control = HomeControl

    @State private var isSharing = false
    @State private var showsLyrics = false
    @State private var showsList = false

    @FocusState private var focused: Control?
    /// The last of the controls here to hold the focus.
    @State private var lastControl: Control?
    /// Until when a tune-in keeps play in focus while the page settles.
    @State private var seatsPlayUntil: Date?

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
                    .padding(.top, HomeLayout.heroControlsTop(
                        hasScrubber: hasScrubber(hero.station)
                    ))
            }
            corner(hero: hero?.station)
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
        .accessibilityHidden(!isActive)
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
        Task { @MainActor in
            // Focusable first: the page has just come up.
            try? await Task.sleep(for: .milliseconds(60))
            focused = .play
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
            hasPlaylist: station?.kind == .playlist,
            hasLyrics: station.map(LyricsButton.shows(for:)) ?? false,
            hasSubtitles: !player.subtitles.options.isEmpty,
            hasFireplace: fireplace.isAvailable
        )
    }

    private var takesFocus: Bool { isActive && !isLocked }

    // MARK: - The top right corner

    /// The station's favorite, sharing, the screensaver now and the night
    /// modes, then Settings, on the brand's line.
    private func corner(hero station: Station?) -> some View {
        // Reached by going right past the last button, not by Up: the
        // corner turns focusable once `toCorner` asks for it (or with no
        // buttons, at once).
        // Up from the topmost control reaches it (the user asked: "when i
        // press to top the user can focus on the top buttons too"); Right
        // past the last button too (`toCorner`).
        let reachable = takesFocus
        return HStack(alignment: .top, spacing: CircleControl.gap) {
            backToList(isFocusable: reachable)
            Spacer(minLength: 0)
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
                cornerButton(.rest, "sparkles.tv", "Ascunde butoanele",
                             isFocusable: reachable) { onCommand(.restNow) }
            }
            FireplaceCornerButton(
                settings: fireplace,
                isFocusable: reachable,
                focus: $focused,
                control: .fireplace,
                onMove: downToPlay
            )
            CornerSlot(name: SleepTimerButton.name(nightModes), isFocused: focused == .sleep) {
                SleepTimerButton(nightModes: nightModes)
                    .disabled(!reachable)
                    .focused($focused, equals: .sleep)
                    .onMoveCommand(perform: downToPlay)
            }
            cornerButton(.settings, "gearshape", "Setări", isFocusable: reachable,
                         action: onOpenSettings)
        }
        .padding(.horizontal, HomeLayout.margin)
        .padding(.top, HomeLayout.topBarTop)
        .frame(maxWidth: .infinity, alignment: .topTrailing)
        // Across the screen: Up from anywhere under it lands here.
        .focusSection()
        .animation(.easeInOut(duration: 0.25), value: fireplace.isAvailable)
    }

    /// The way back to the list, where the brand stands on the list (the
    /// user: "on the station page add a back button or toate statiile"):
    /// named for where it leads, as the remote's Back goes there too.
    private func backToList(isFocusable: Bool) -> some View {
        BackButton(title: "Toate posturile", action: onBack)
            .frame(height: HomeLayout.cornerButtonSide)
            .disabled(!isFocusable)
            .focused($focused, equals: .back)
            .onMoveCommand(perform: downToPlay)
    }

    /// Down from the sleep timer, a menu, which tvOS moves out of by
    /// itself only sideways: play.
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

    /// Right past the last button: the corner takes the focus.
    private func reachCorner() {
        focused = .list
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
            // Its place stays when the song has none: nothing moves.
            LyricsButton(
                station: station,
                heardClock: appState.heardClock,
                isPresented: $showsLyrics,
                size: HomeLayout.heroSmallSide
            )
            .disabled(!takesFocus)
            .focused($focused, equals: .lyrics)
            .focusedName("Versuri", isFocused: focused == .lyrics, side: HomeLayout.heroSmallSide)
            // A video's subtitles, when its stream has some (the user: "the
            // subtitles doesn't work"): the station page had lost the
            // button the full-screen player has.
            SubtitlesButton(
                subtitles: player.subtitles,
                size: HomeLayout.heroSmallSide,
                isFocusable: takesFocus
            )
            .focused($focused, equals: .subtitles)
            .focusedName("Subtitrări", isFocused: focused == .subtitles,
                         side: HomeLayout.heroSmallSide)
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
        switch control {
        case .toCorner:
            if lastControl?.isInCorner == true {
                // Down from the corner: back to playback.
                focused = .play
            } else {
                reachCorner()
            }
        case .some(let control):
            lastControl = control
            PlayerFocus.shared.set(!control.isInCorner)
            focus.controlsTookFocus()
        case nil:
            break
        }
    }
}

/// What takes focus at the top of the home screen (`HomeChrome`).
enum HomeControl: Hashable {
    case back, favorite, share, rest, fireplace, sleep, settings
    case previous, play, next, like, dislike, lyrics, subtitles, list
    /// A playlist item's progress, over the buttons.
    case scrubber
    /// A playlist's line under the title: its items.
    case playlist
    /// Out of sight right of the last button: Right from there takes
    /// the focus up to the corner.
    case toCorner

    var isInCorner: Bool {
        [.back, .list, .favorite, .share, .rest, .fireplace, .sleep, .settings].contains(self)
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
        hasLyrics: Bool,
        hasSubtitles: Bool = false,
        hasFireplace: Bool = false
    ) -> HomeControl {
        guard hasButtons else { return .settings }
        switch last {
        case nil, .toCorner?: return .play
        case .scrubber? where !hasScrubber: return .play
        case .playlist? where !hasPlaylist: return .play
        case .lyrics? where !hasLyrics: return .play
        case .subtitles? where !hasSubtitles: return .play
        case .fireplace? where !hasFireplace: return .play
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

/// The sleep timer, a round button of its own beside Settings (the user:
/// "move somn button to be a native button and the settings will open
/// directly all settings"): a press lists the delays. Pink while it runs.
/// In the station page's corner and the list's.
struct SleepTimerButton: View {
    @ObservedObject var nightModes: NightModes

    var body: some View {
        let isOn = nightModes.sleepsAt != nil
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
            Image(systemName: isOn ? "moon.zzz.fill" : "moon.zzz")
                .font(.system(size: HomeLayout.cornerButtonSide * 0.375, weight: .bold))
                .foregroundStyle(isOn ? Theme.primary : Color.primary)
                .frame(width: HomeLayout.cornerButtonSide * 0.65,
                       height: HomeLayout.cornerButtonSide * 0.65)
        }
        .menuStyle(.button)
        .circleButtonStyle()
        .buttonBorderShape(.circle)
        .frame(width: HomeLayout.cornerButtonSide, height: HomeLayout.cornerButtonSide)
        .accessibilityLabel(Self.name(nightModes))
    }

    /// "Somn", and the time it ends while it runs.
    static func name(_ nightModes: NightModes) -> String {
        guard let sleepsAt = nightModes.sleepsAt else { return "Somn" }
        return "Somn · până la \(sleepsAt.formatted(date: .omitted, time: .shortened))"
    }
}
