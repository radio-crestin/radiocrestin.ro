import SwiftUI

/// Full-screen Now Playing — large artwork, station + song metadata,
/// recent song history, and a row of playback controls (play/pause,
/// like, dislike, favorite, share). Pressing menu/back returns to the
/// home screen.
struct NowPlayingView: View {
    let station: Station
    let isFavorite: Bool
    /// Where the listener is on the station's broadcast timeline: where
    /// its song clock puts the audio (`AppState.heardClock`).
    let heardClock: HeardClock
    @ObservedObject var player: AudioPlayer
    @ObservedObject var songHistory: SongHistoryStore
    /// The listener's likes and dislikes, kept per song across launches.
    @ObservedObject var songRatings: SongRatings
    /// When the screen rests into its idle mode (see `AmbientView`).
    @ObservedObject var ambient: AmbientSettings
    /// The background pictures behind the player and its idle mode.
    let gallery: BackgroundGallery
    /// Opened from the home screen's screensaver: the idle screen shows
    /// first and the controls fade in over the same picture.
    var opensResting = false
    /// The dimmed screen and the sleep timer, set from the moon button.
    @ObservedObject var nightModes: NightModes

    let onBack: () -> Void
    let onToggleFavorite: () -> Void
    /// The station the channel key's next tunes in, for the YouTube page's
    /// "Postul următor".
    var nextStation: Station? = nil
    let onPrev: () -> Void
    let onNext: () -> Void

    @State private var isSharing = false
    @State private var choosesNightModes = false
    /// Counts the presses on the screensaver button: each shows the
    /// resting screen at once.
    @State private var restNow = 0
    /// Whether the playlist's items held the focus last, not the controls.
    @State private var focusWasInList = false
    @State private var listRefocus = 0
    /// A song of "Melodii recente" whose YouTube link (its video, or the
    /// search for it) shows as a code.
    @State private var songOnYouTube: SongEntry?
    @State private var youTubeStatus: YouTubeOpenStatus?
    /// Left or right in a playlist's list moved to another station; its
    /// list takes the focus (see `PlaylistItemsList.carriesFocus`).
    @State private var listCarriesFocus = false
    /// The YouTube clip the QR code opens on the phone: the one focused
    /// last, else the first.
    @State private var phoneClip: PlaylistItem?
    /// Changed to give the focus to the first clip of a YouTube playlist.
    @State private var clipsFocus = 0

    /// Focus scope used to mark the play/pause button as the preferred
    /// default focus target on entry. The user wants pause/resume to be
    /// the canonical first action, not the back button.
    @Namespace private var focusScope

    /// Programmatic focus binding used to seat focus on the play button
    /// on entry. `prefersDefaultFocus(_:in:)` alone wasn't reliable when
    /// each control sits inside a label-stack `VStack` — the focus
    /// engine ended up on the leftmost focusable. An explicit
    /// `FocusState` set in `.task` deterministically wins.
    enum ControlFocus: Hashable {
        case play
        /// "Postul următor": where the focus lands on a station reached
        /// with it (`arrivedByNext`).
        case next
        /// The favorite, in the top-right corner.
        case favorite
        case nightModes
        /// The Share button, which gets focus back when the share sheet
        /// closes: left to itself, the focus engine picked the back button
        /// in the top-left corner.
        case share
    }
    @FocusState private var controlFocus: ControlFocus?
    /// "Postul următor" on the page of a station that can't play here.
    @FocusState private var nextStationFocused: Bool
    /// This station was reached with "Postul următor": its page opens with
    /// the focus on its own "next" (the user: "when i press on the next
    /// station, make sure that the next station page is focused also on
    /// the next button").
    @State private var arrivedByNext = false

    /// Drives the live playlist sync: poll only while this screen is
    /// visible AND the scene is active.
    @Environment(\.scenePhase) private var scenePhase

    /// Sizes the backdrop's picture as the artwork's (see
    /// `backgroundArtwork`).
    @Environment(\.displayScale) private var displayScale

    /// While the API is under maintenance the song's like and dislike and
    /// "Melodii recente", which need it, do not show.
    @Environment(\.maintenanceNotice) private var maintenance

    var body: some View {
        ZStack {
            if station.hasOnlyUnplayableItems
                && player.currentPlaylistItem == nil {
                // Playlist whose entries (YouTube clips/playlists or
                // unknown types) can't be embedded on tvOS. Explain
                // rather than showing a broken player. (Cleared
                // automatically if a live sync brings playable items
                // and playback starts.) Checked first: a refresh that
                // leaves only clips lists them, not an empty playlist.
                unavailableLayout(
                    icon: "play.rectangle.on.rectangle",
                    message: youTubeItems.isEmpty
                        ? "Acest playlist nu poate fi redat aici. Alege alt post."
                        : "Aceste clipuri se deschid în YouTube. Alege un clip sau scanează codul QR cu telefonul.",
                    phoneURL: shareURL,
                    youTubeItems: youTubeItems
                )
            } else if player.playlistDepleted {
                // A live sync removed every playable item mid-session.
                unavailableLayout(
                    icon: "rectangle.on.rectangle.slash",
                    message: "Playlistul nu mai conține nimic de redat. Conținutul a fost actualizat între timp — încearcă din nou mai târziu.",
                    phoneURL: nil
                )
            } else if player.isVideoContent {
                // TV station or a playlist video item — full-bleed video
                // with a self-managing auto-hiding control overlay.
                VideoNowPlaying(
                    station: station,
                    player: player,
                    listCarriesFocus: $listCarriesFocus,
                    isFavorite: isFavorite,
                    onBack: onBack,
                    onToggleFavorite: onToggleFavorite,
                    onPrevStation: onPrev,
                    onNextStation: onNext
                )
            } else {
                audioLayout
            }
        }
        .onExitCommand {
            if isSharing { closeShareSheet() } else { onBack() }
        }
        .onChange(of: station.id) { _, _ in focusNextAfterStep() }
        .fullScreenCover(item: $songOnYouTube) { song in
            SongOnYouTubeSheet(song: song, onDismiss: { songOnYouTube = nil })
                .presentationBackground(.clear)
        }
        // Live playlist sync: the engine polls a playlist while this
        // screen shows and the scene is active, or for as long as the
        // station plays when it sets its own refresh (`PlaylistRefresh`).
        // Prev/next swapping the station under this view need nothing
        // here: the engine follows the station it plays.
        .onAppear { pageVisibilityChanged() }
        .onDisappear { player.playlistPageClosed() }
        .onChange(of: scenePhase) { _, _ in pageVisibilityChanged() }
        .onChange(of: station.id) { _, _ in
            // A radio has no list to take the focus carried to it.
            if station.kind != .playlist { listCarriesFocus = false }
        }
    }

    private func pageVisibilityChanged() {
        if scenePhase == .active {
            player.playlistPageOpened()
        } else {
            player.playlistPageClosed()
        }
    }

    // MARK: - Audio layout (radio + playlist audio items)

    private var audioLayout: some View {
        ZStack {
            // Background blur ignores the safe area so it bleeds to the
            // edges; everything else respects safe area so back button +
            // controls don't disappear into the TV's overscan area.
            ZStack {
                Theme.background
                backgroundArtwork
            }
            .ignoresSafeArea()

            // The artwork, and beside it the station, the song and the
            // buttons, from the artwork's top edge.
            HStack(alignment: .top, spacing: Theme.Spacing.xxl) {
                // A little under the column's top, level with the title.
                artwork
                    .padding(.top, Self.artworkDrop)
                metadataAndControls
            }
            // Full-width focus sections, here and around the top bar: the
            // focus engine only moves to what lies in the direction
            // pressed, and the back button in the corner is above none of
            // the controls, so Up never reached it. Down from it comes
            // back to play/pause, where the screen opens, rather than to
            // the leftmost control under the corner.
            .frame(maxWidth: .infinity)
            .focusSection()
            .defaultFocus($controlFocus, .play, priority: .userInitiated)
            .padding(.horizontal, Theme.Spacing.xxl)
            .padding(.bottom, Theme.Spacing.xxl)
            .padding(.top, Self.contentTop)
            // From the top, not centred: a radio's column and a playlist's
            // differ in height, and centred, the artwork and the station's
            // name moved from one station to the next.
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)

            // The back button in the top-left corner, reached only by
            // Left from the first button (see `backButton`).
            VStack {
                HStack(alignment: .center) {
                    backButton
                    Spacer()
                    cornerActions
                }
                .focusSection()
                Spacer()
            }
            .padding(Theme.Spacing.lg)
            // The share sheet keeps focus: Up from its button would
            // otherwise land on the back button behind it.
            .disabled(isSharing)

            if isSharing {
                StationShareSheet(station: station, onDismiss: closeShareSheet)
                .transition(.opacity)
            }

            IdleOverlay(
                delay: ambient.screensaverDelay,
                isEnabled: !isSharing && !choosesNightModes,
                startsShowing: opensResting,
                showRequest: restNow,
                onWake: focusAfterRest
            ) {
                AmbientView(station: station, player: player, gallery: gallery,
                            lyrics: AmbientLyricsSource(heardClock: heardClock,
                                                        showsWords: ambient.showsRestingLyrics))
                    .nightDimmed(by: nightModes)
            }
        }
        // Default focus is owned by the play/pause button rather than the
        // back button — the user wants pause/resume to be the canonical
        // first action on entry. `prefersDefaultFocus(_:in:)` alone was
        // unreliable once each control sat inside a label-stack VStack
        // (focus engine kept landing on the leftmost focusable), so we
        // also seat focus explicitly via `controlFocus` in `.task`.
        .focusScope(focusScope)
        .task {
            // Yield once so the focus engine has the focusable nodes
            // registered before we ask one of them to take focus.
            try? await Task.sleep(nanoseconds: 50_000_000)
            controlFocus = .play
        }
    }

    private var isPlaylist: Bool { station.kind == .playlist }

    // MARK: - Unavailable fallback (YouTube-only / emptied playlist)

    /// Why nothing plays, beside a code that opens the station on the
    /// phone (`phoneURL`), where YouTube plays. The first clip holds the
    /// focus; "Următorul post" stands right of the clips' heading. Back
    /// returns to the list, on the card
    /// this page was opened from, and the remote's channel keys move to
    /// the station before or after.
    private func unavailableLayout(
        icon: String,
        message: String,
        phoneURL: URL?,
        youTubeItems: [PlaylistItem] = []
    ) -> some View {
        ZStack {
            Theme.background.ignoresSafeArea()
            backgroundArtwork.ignoresSafeArea()
            // The way back stands over the icon, on the column's edge, and
            // the whole page sits lower, clear of it (the user: "the inapoi
            // la posturi is not over the icon, move the entire things a bit
            // lower so that everything is nicely arranged on the screen").
            VStack(alignment: .leading, spacing: Theme.Spacing.xl) {
                backButton
                HStack(alignment: .center, spacing: 96) {
                    unavailableExplanation(
                        icon: icon,
                        message: message,
                        youTubeItems: youTubeItems
                    )
                    if let phoneURL {
                        phoneCode(for: phoneURL, clip: shownClip(of: youTubeItems))
                    }
                }
            }
            .padding(Theme.Spacing.xxl)
            .padding(.top, Theme.Spacing.xl)
            .focusSection()
        }
        // Again for each station the channel keys bring here: the first
        // clip (the user: "focus directly on the first video, not on the
        // next button"), else "Următorul post", else the way back.
        .task(id: station.id) {
            try? await Task.sleep(nanoseconds: 50_000_000)
            if !youTubeItems.isEmpty {
                clipsFocus += 1
            } else if nextStation != nil {
                nextStationFocused = true
            } else {
                backButtonFocused = true
            }
        }
    }

    private func unavailableExplanation(
        icon: String,
        message: String,
        youTubeItems: [PlaylistItem]
    ) -> some View {
        VStack(alignment: .leading, spacing: Theme.Spacing.lg) {
            Image(systemName: icon)
                .font(.system(size: 64, weight: .semibold))
                .foregroundStyle(Theme.primaryBright)
                .accessibilityHidden(true)
            Text(station.title)
                .font(.system(size: 48, weight: .heavy))
                .foregroundStyle(Theme.textPrimary)
                .lineLimit(2)
            Text(message)
                .font(.system(size: 28))
                .foregroundStyle(Theme.textSecondary)
                .lineSpacing(8)
                .fixedSize(horizontal: false, vertical: true)
            // Right of the clips' heading (the user: "replace Postul
            // următor RVE.. with just Urmatorul post > and aligned to right
            // in that section").
            HStack(alignment: .center) {
                if !youTubeItems.isEmpty { PlaylistHeading(text: "Clipuri") }
                Spacer(minLength: Theme.Spacing.lg)
                if let nextStation {
                    NextStationButton(station: nextStation, action: goToNextStation)
                        .focused($nextStationFocused)
                }
            }
            if !youTubeItems.isEmpty {
                PlaylistItemsList(
                    heading: nil,
                    stationId: station.id,
                    items: youTubeItems,
                    currentIndex: -1,
                    isPlaying: false,
                    visibleRows: 3.5,
                    onPlay: { openInYouTube(youTubeItems[$0]) },
                    playLabel: "Deschide în YouTube",
                    playSymbol: "arrow.up.forward.app",
                    onFocusItem: { phoneClip = $0 },
                    refocus: clipsFocus
                )
                youTubeStatusLine
            }
        }
        .frame(maxWidth: 760, alignment: .leading)
    }

    /// Says that a clip is opening in YouTube, or that it could not.
    private var youTubeStatusLine: some View {
        Text(youTubeStatus?.message ?? " ")
            .font(.system(size: 22, weight: .medium))
            .foregroundStyle(
                youTubeStatus == .failed
                    ? Color.yellow : Theme.textSecondary
            )
            .lineLimit(2)
            // Two lines held whether it says something or not, so the
            // button under it never moves.
            .frame(height: 60, alignment: .topLeading)
            .animation(.easeInOut(duration: 0.25), value: youTubeStatus)
    }

    private func openInYouTube(_ item: PlaylistItem) {
        youTubeStatus = .opening
        Task {
            let opened = await YouTubeLink.open(item)
            youTubeStatus = opened ? nil : .failed
        }
    }

    private var youTubeItems: [PlaylistItem] {
        (station.playlistItems ?? []).filter(\.isYouTube)
    }

    /// The clip the QR code opens: the one focused last, while it is still
    /// in this station's list, else the first.
    private func shownClip(of items: [PlaylistItem]) -> PlaylistItem? {
        if let phoneClip, items.contains(phoneClip) { return phoneClip }
        return items.first
    }

    /// The QR code on its white plate (scanners need the contrast), with
    /// what it opens under it. With a `clip`, it opens the playlist at that
    /// clip and follows the focus through the list.
    private func phoneCode(for page: URL, clip: PlaylistItem?) -> some View {
        let link = clip.flatMap {
            StationLink.playlistItem(slug: station.slug, item: $0)
        } ?? page
        return VStack(spacing: Theme.Spacing.md) {
            QRCodeView(string: link.absoluteString)
                .frame(width: 300, height: 300)
                .padding(Theme.Spacing.lg)
                .background(.white, in: RoundedRectangle(cornerRadius: 24))
                .accessibilityLabel(
                    "Cod QR pentru \(clip?.title ?? station.title)"
                )
            Text("Scanează cu telefonul")
                .font(.system(size: 24, weight: .semibold))
                .foregroundStyle(Theme.textPrimary)
            Text(clip.map { "Deschide „\($0.title)”" } ?? station.title)
                .font(.system(size: 22, weight: .medium))
                .foregroundStyle(Theme.primaryBright)
                .lineLimit(1)
                .contentTransition(.opacity)
                .animation(.easeInOut(duration: 0.2), value: clip?.id)
            Text("în aplicația Radio Creștin")
                .font(.system(size: 20))
                .foregroundStyle(Theme.textSecondary)
        }
        .frame(width: 348)
    }

    // MARK: - Artwork

    @FocusState private var backButtonFocused: Bool

    private var backButton: some View {
        BackButton(title: "Înapoi la posturi", action: onBack)
            .focused($backButtonFocused)
    }

    /// The station after, its page opening on its own "next".
    private func goToNextStation() {
        arrivedByNext = true
        onNext()
    }

    /// The station reached with "Postul următor" shows: the focus goes to
    /// its "next" once its layout is up, the next-station button of a page
    /// that can't play, or the player's next.
    private func focusNextAfterStep() {
        guard arrivedByNext else { return }
        arrivedByNext = false
        Task { @MainActor in
            try? await Task.sleep(nanoseconds: 120_000_000)
            if station.hasOnlyUnplayableItems, player.currentPlaylistItem == nil {
                nextStationFocused = true
            } else if !player.isVideoContent {
                controlFocus = .next
            }
        }
    }

    /// Left from the first button reaches the back button, which stands
    /// up and to the left, where the focus engine looks for nothing.
    private func goBackButton(_ direction: MoveCommandDirection) {
        if direction == .left { backButtonFocused = true }
    }

    /// Up from a button: the back button, which stands too far to the
    /// left for the focus engine to find. Right from the last one: the
    /// favorite and share in the opposite corner.
    private func controlMoved(_ direction: MoveCommandDirection) {
        if direction == .up { backButtonFocused = true }
    }

    private func lastControlMoved(_ direction: MoveCommandDirection) {
        controlMoved(direction)
        if direction == .right { controlFocus = .favorite }
    }

    /// The favorite and sharing, in the top-right corner, opposite the
    /// back button: reached by going right past the last button.
    private var cornerActions: some View {
        HStack(spacing: CircleControl.gap) {
            CircleControl(
                icon: isFavorite ? "heart.fill" : "heart",
                tint: isFavorite ? Theme.primary : Theme.textPrimary,
                isSelected: isFavorite,
                label: isFavorite ? "Elimină din favorite" : "Adaugă la favorite",
                size: Self.smallSide,
                onFocusChange: controlFocusChanged,
                action: onToggleFavorite
            )
            .focused($controlFocus, equals: .favorite)
            .onMoveCommand(perform: cornerMoved)
            shareButton
                .onMoveCommand(perform: cornerMoved)
            CircleControl(
                icon: "xmark",
                label: "Ascunde butoanele",
                size: Self.smallSide,
                onFocusChange: controlFocusChanged
            ) { restNow += 1 }
            .onMoveCommand(perform: cornerMoved)
            CircleControl(
                icon: nightModesOn ? "moon.zzz.fill" : "moon.zzz",
                tint: nightModesOn ? Theme.primary : Theme.textPrimary,
                isSelected: nightModesOn,
                label: "Moduri de noapte",
                size: Self.smallSide,
                onFocusChange: controlFocusChanged
            ) { choosesNightModes = true }
            .focused($controlFocus, equals: .nightModes)
            .onMoveCommand(perform: cornerMoved)
        }
        .sheet(isPresented: $choosesNightModes) {
            NightModesSheet(modes: nightModes, onClose: { choosesNightModes = false })
        }
    }

    private var nightModesOn: Bool {
        nightModes.sleepsAt != nil
    }

    /// Down from the corner: back to playback.
    private func cornerMoved(_ direction: MoveCommandDirection) {
        if direction == .down { controlFocus = .play }
    }

    /// Square artwork slot shared by both branches of `artwork`, so a
    /// playlist item's cover and a station logo occupy the same space.
    private static let artworkSide: CGFloat = 400
    private static let artworkCornerRadius: CGFloat = 28
    /// From the screen's top to the artwork and the column, under the
    /// back button's row.
    private static let contentTop: CGFloat = 200
    private static let artworkDrop: CGFloat = 24

    @ViewBuilder
    private var artwork: some View {
        Group {
            if isPlaylist,
               let thumb = player.currentPlaylistItem?.thumbnailUrl,
               let url = URL(string: thumb) {
                // Prefer the playlist item's own artwork (e.g. episode
                // cover) over the station logo.
                AsyncImage(url: url, transaction: Transaction(animation: .easeInOut)) { phase in
                    if let image = phase.image {
                        AspectFillImage(image: image)
                    } else {
                        StationArtwork(
                            station: station,
                            cornerRadius: Self.artworkCornerRadius
                        )
                    }
                }
                .frame(width: Self.artworkSide, height: Self.artworkSide)
                .clipShape(
                    RoundedRectangle(cornerRadius: Self.artworkCornerRadius)
                )
            } else {
                StationArtwork(
                    station: station,
                    cornerRadius: Self.artworkCornerRadius,
                    targetSize: CGSize(
                        width: Self.artworkSide,
                        height: Self.artworkSide
                    )
                )
            }
        }
        .shadow(color: .black.opacity(0.6), radius: 32, x: 0, y: 12)
    }

    /// The artwork's picture, the song cover or else the logo, blurred
    /// behind the screen as on Android TV. It asks for the artwork's own
    /// URLs, so the picture comes from memory instead of a second download
    /// and decoding at another size.
    private var backgroundArtwork: some View {
        PlayerBackdrop(gallery: gallery, station: station) { blurredArtwork }
    }

    private var blurredArtwork: some View {
        Theme.background
            .overlay {
                ArtworkImage(
                    urls: StationArtwork.urls(
                        for: station,
                        width: Self.artworkSide,
                        scale: displayScale
                    ),
                    standIns: StationArtwork.standIns(for: station, scale: displayScale),
                    station: station.id
                )
            }
            // Opaque because the picture is now cropped to the screen: a
            // regular blur would fade every cropped edge into the dark
            // background, ringing the backdrop with a vignette whose sides
            // depend on the logo's proportions.
            .blur(radius: 60, opaque: true)
            // 0.65 left a white logo's backdrop at #595959, where the small
            // captions measured 3.3:1; 0.78 keeps it near #383838.
            .overlay(Color.black.opacity(0.78))
            .accessibilityHidden(true)
    }

    // MARK: - Right column

    @ViewBuilder
    private var metadataAndControls: some View {
        if isPlaylist {
            playlistMetadataAndControls
        } else {
            radioMetadataAndControls
        }
    }

    private var radioMetadataAndControls: some View {
        VStack(alignment: .leading, spacing: Theme.Spacing.md) {
            // The station's name, large, at the column's top (the user: "in
            // the player page, make the station bigger, with minimal layout
            // shift"); a new station's comes as a cut.
            stationLine
                .cutsOnStationChange(station.id)
            // Under it, room for a song, its title line and an artist: blank
            // without a song (its name was the station's before), and the
            // controls under the room keep their place whatever comes, an
            // artist or none. One title line: room for a second one left a
            // gap over the controls for most songs.
            ZStack(alignment: .topLeading) {
                songLines(title: " ", artist: " ")
                    .hidden()
                    .accessibilityHidden(true)
                songLines(
                    title: station.songTitle,
                    artist: station.songArtist
                )
                // Added to the last block rather than laid over it while
                // the two cross (see `compositingGroup` below): what both
                // show, as an artist with two songs in a row, stays as it
                // is through the fade. Two layers at half opacity dimmed it
                // by a quarter halfway, a blink.
                .blendMode(.plusLighter)
                // Another song or station fades in over the last as a
                // whole and in place, as the artwork beside it does. One
                // faded out before the next faded in blinked (60 fps
                // recordings, 2026-10-31).
                .id(shownSong)
                .transition(.opacity)
            }
            // The blocks add up among themselves, then show over the
            // backdrop as usual: added to the backdrop, the grey text
            // would have turned lighter.
            .compositingGroup()
            // The app's content-change fade, for a new song: another
            // station is a cut (`StationChange`).
            .animation(.easeInOut(duration: 0.25), value: shownSong)
            .cutsOnStationChange(station.id)

            // Under the room, which only the longest songs fill.
            controls

            // A connection failure, laid over the room between the
            // buttons and "Melodii recente" rather than taking a line of
            // its own: the list stands that much higher.
            recentSongs
                .padding(.top, Theme.Spacing.md)
                .overlay(alignment: .topLeading) {
                    statusLine.offset(y: -Theme.Spacing.md - 10)
                }
        }
        // Cap the column so giant station logos / song titles don't push
        // the controls off screen.
        .frame(maxWidth: 900, alignment: .leading)
    }

    /// The artist (the user: "show the artist ABOVE the song title") over
    /// the song title (one line), each blank without one: the title keeps
    /// its place with an artist or none.
    private func songLines(title: String, artist: String) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(artist.isEmpty ? " " : artist)
                .font(.system(size: 28))
                .foregroundStyle(Theme.textSecondary)
                .lineLimit(1)
                .accessibilityHidden(artist.isEmpty)
            // One line at one size: nothing under it or beside it moves
            // from song to song. A long one slides now and then.
            MarqueeText(text: title.isEmpty ? " " : title,
                        font: .system(size: 56, weight: .heavy))
                .foregroundStyle(Theme.textPrimary)
                .accessibilityHidden(title.isEmpty)
        }
    }

    // MARK: - Playlist audio column

    private var playlistMetadataAndControls: some View {
        VStack(alignment: .leading, spacing: Theme.Spacing.lg) {
            // The station's name as large as a radio's, and where it loads
            // or is paused, then which item plays.
            HStack(spacing: Theme.Spacing.md) {
                Text(station.title)
                    .font(.system(size: Self.stationNameSize, weight: .bold))
                    .foregroundStyle(Theme.textPrimary)
                    .lineLimit(1)
                if player.playlistCount > 0 {
                    Text("\(player.playlistIndex + 1) din \(player.playlistCount)")
                        .font(.system(size: 18, weight: .semibold))
                        .foregroundStyle(.white)
                        .padding(.horizontal, 12)
                        .padding(.vertical, 4)
                        .background(Theme.primary, in: Capsule())
                }
            }

            // One line: the buttons and the list under it keep their place
            // from item to item. A long one slides now and then.
            MarqueeText(
                text: player.currentPlaylistItem?.title ?? " ",
                font: .system(size: 52, weight: .heavy)
            )
            .foregroundStyle(Theme.textPrimary)

            playlistControls
                .padding(.top, Theme.Spacing.sm)

            // Under the buttons: down from them, then on to the list. In
            // place from the start, its length shown once known, so nothing
            // moves when the clip starts.
            VodScrubber(
                position: player.vodPosition,
                duration: player.vodDuration,
                onSeek: player.seek(to:),
                onPress: player.togglePlayPause
            )

            statusLine

            if player.playlistCount > 0 {
                PlaylistItemsList(
                    stationId: station.id,
                    items: player.playlistItems,
                    currentIndex: player.playlistIndex,
                    isPlaying: player.wantsToPlay,
                    onPlay: player.playItem(at:),
                    onRestart: { player.seek(to: 0) },
                    onPrevStation: onPrev,
                    onNextStation: onNext,
                    onFocusMove: { focusWasInList = true },
                    carriesFocus: $listCarriesFocus,
                    refocus: listRefocus
                )
            }
        }
        .frame(maxWidth: 900, alignment: .leading)
    }

    private var playlistControls: some View {
        HStack(alignment: .center, spacing: CircleControl.gap) {
            controlSlot {
                CircleControl(
                    icon: "backward.fill",
                    label: "Anterior",
                    onFocusChange: controlFocusChanged
                ) { PlaylistStep.previous(player, orStation: onPrev) }
                .onMoveCommand { direction in
                    goBackButton(direction)
                    controlMoved(direction)
                }
            }
            controlSlot(width: Self.playSide) {
                CircleControl(
                    icon: "play.fill",
                    isPrimary: true,
                    systemPause: player.wantsToPlay,
                    label: playPauseLabel,
                    size: Self.playSide,
                    isLoading: player.isConnecting,
                    onFocusChange: controlFocusChanged
                ) { player.togglePlayPause() }
                .contextMenu {
                    PlayerMenu(
                        isFavorite: isFavorite,
                        onRestart: { player.seek(to: 0) },
                        onPrevStation: onPrev,
                        onNextStation: onNext,
                        onToggleFavorite: onToggleFavorite
                    )
                }
                .prefersDefaultFocus(true, in: focusScope)
                .focused($controlFocus, equals: .play)
                .onMoveCommand(perform: controlMoved)
            }
            controlSlot {
                CircleControl(
                    icon: "forward.fill",
                    label: "Următorul",
                    onFocusChange: controlFocusChanged
                ) { PlaylistStep.next(player, orStation: onNext) }
                .onMoveCommand(perform: lastControlMoved)
            }
        }
    }

    /// The station's name, large, listeners and rating, and where it loads
    /// or is paused, always in the same place.
    private var stationLine: some View {
        ZStack(alignment: .leading) {
            // The height of the name, the line's tallest text.
            Text(" ")
                .font(.system(size: Self.stationNameSize, weight: .bold))
                .hidden()
                .accessibilityHidden(true)
            stationLineItems
                // One line at its natural width, far narrower than the
                // column. Laid out in the song block's reserved space, the
                // line could be offered a few points less and wrap the
                // review count ("(1" over ")"). Fixed on the items, not
                // around the stack: there the items were handed the line's
                // width to share out, and Radio Gosen's "(244)" shrank to
                // "(…".
                .fixedSize(horizontal: true, vertical: false)
        }
    }

    private var stationLineItems: some View {
        HStack(spacing: Theme.Spacing.md) {
            StationInfoLine(station: station, size: 24, nameSize: Self.stationNameSize)
        }
    }

    /// The station's name on the page, over the song (the song's is 56).
    private static let stationNameSize: CGFloat = 40

    /// Fixed-height status line that surfaces the connection spinner (or
    /// the wait before another try once every stream failed) or the
    /// stream error. Action labels are no longer rendered here — each
    /// button shows its own label directly below it (see `controls`),
    /// which puts the descriptor right under the user's focused target.
    private var statusLine: some View {
        HStack(spacing: 10) {
            switch player.state {
            // Connecting shows as a spinner in the play button.
            case .failed(let message):
                Image(systemName: "exclamationmark.triangle.fill")
                    .foregroundStyle(.yellow)
                Text(message)
                    .foregroundStyle(Color.red.opacity(0.9))
                    .lineLimit(1)
            case .idle, .connecting, .playing, .paused:
                // Reserve the row's vertical space so a failure doesn't
                // push the recent-songs list down.
                Text(" ")
                    .accessibilityHidden(true)
            }
        }
        .font(.system(size: 22, weight: .medium))
        .frame(height: 40, alignment: .center)
        // Leading, like the song title, the controls and the history
        // around it; centred, the spinner floated alone mid-column.
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    /// What the song block shows, to fade from one to the next.
    private var shownSong: [String] {
        [station.slug, station.songTitle, station.songArtist]
    }

    /// "Pauză" while the listener wants audio, connecting included, so the
    /// button can cancel a connection or a retry; "Redă" otherwise.
    private var playPauseLabel: String {
        player.wantsToPlay ? "Pauză" : "Redă"
    }

    // MARK: - Controls

    /// The player's buttons, in one line and three groups: playback (the
    /// station before, play or pause, the station after), then what is
    /// about the song (like, dislike), then what is about the station
    /// (favorite, share).
    ///
    /// They stood as one cluster at first, the like and the dislike on
    /// either side of playback and the heart after them: nothing told
    /// that a thumb rates the song while the heart keeps the station.
    /// The two groups after playback now say what they are about.
    ///
    /// One line still: left and right move through all of them, from
    /// the play button, which holds focus when the screen opens.
    private var controls: some View {
        // The shown song's like or dislike, as saved for it.
        let rating = songRatings.rating(of: station)
        let liked = rating == .liked
        let disliked = rating == .disliked
        // One line: playback, its play button the larger, then, set apart
        // on the right, the song's like and dislike. The favorite and
        // sharing are in the top-right corner (`cornerActions`).
        return HStack(alignment: .center, spacing: CircleControl.gap) {
            controlSlot {
                CircleControl(
                    icon: "backward.fill",
                    label: "Postul anterior",
                    onFocusChange: controlFocusChanged,
                    action: onPrev
                )
                .onMoveCommand { direction in
                    goBackButton(direction)
                    controlMoved(direction)
                }
            }
            controlSlot(width: Self.playSide) {
                CircleControl(
                    icon: "play.fill",
                    isPrimary: true,
                    systemPause: player.wantsToPlay,
                    label: playPauseLabel,
                    size: Self.playSide,
                    isLoading: player.isConnecting,
                    onFocusChange: controlFocusChanged
                ) {
                    player.togglePlayPause()
                }
                .contextMenu {
                    PlayerMenu(
                        isFavorite: isFavorite,
                        onPrevStation: onPrev,
                        onNextStation: onNext,
                        onToggleFavorite: onToggleFavorite
                    )
                }
                .prefersDefaultFocus(true, in: focusScope)
                .focused($controlFocus, equals: .play)
                .onMoveCommand(perform: controlMoved)
            }
            controlSlot {
                CircleControl(
                    icon: "forward.fill",
                    label: "Postul următor",
                    onFocusChange: controlFocusChanged,
                    action: goToNextStation
                )
                .focused($controlFocus, equals: .next)
                // The last button under maintenance, without the song's.
                .onMoveCommand(perform: maintenance == nil ? controlMoved : lastControlMoved)
            }
            if maintenance == nil {
                Color.clear.frame(width: Self.groupGap - CircleControl.gap, height: 1)
                ratingControls(liked: liked, disliked: disliked)
            }
        }
        // The words of the song heard, ready for the playing screen; their
        // switch is in the station page's Settings menu.
        .task(id: station.songId) {
            await LyricsToggle.preload(for: station)
        }
    }

    /// The shown song's like and dislike.
    @ViewBuilder
    private func ratingControls(liked: Bool, disliked: Bool) -> some View {
        controlSlot(width: Self.smallSide) {
            CircleControl(
                icon: liked ? "hand.thumbsup.fill" : "hand.thumbsup",
                tint: liked ? Theme.primary : Theme.textPrimary,
                isSelected: liked,
                label: "Îmi place",
                size: Self.smallSide,
                onFocusChange: controlFocusChanged
            ) {
                songRatings.press(.liked, for: station)
            }
            .onMoveCommand(perform: controlMoved)
        }
        controlSlot(width: Self.smallSide) {
            CircleControl(
                icon: disliked
                    ? "hand.thumbsdown.fill"
                    : "hand.thumbsdown",
                tint: disliked ? Theme.primary : Theme.textPrimary,
                isSelected: disliked,
                label: "Nu-mi place",
                size: Self.smallSide,
                onFocusChange: controlFocusChanged
            ) {
                songRatings.press(.disliked, for: station)
            }
            .onMoveCommand(perform: lastControlMoved)
        }
    }

    /// Between playback and the other buttons.
    private static let groupGap: CGFloat = 56

    /// The play button, larger than the others on its line.
    private static let playSide: CGFloat = 100
    /// The song's and the station's buttons, under playback.
    private static let smallSide: CGFloat = 64

    private static let controlSide = CircleControl.side

    /// A control in its place on the playback line. No name shows under
    /// it: the symbols say what they do, and VoiceOver reads their labels.
    private func controlSlot<Content: View>(
        width: CGFloat = controlSide,
        @ViewBuilder content: () -> Content
    ) -> some View {
        content().frame(width: width)
    }

    /// The controls are back from the resting screen: the focus goes to
    /// the play button, or to the item that plays when the list held it.
    private func focusAfterRest() {
        // Over a paused station a click plays it again (`restWoken`).
        player.restWoken(byClick: ActivityMonitor.shared.wokeByClick)
        if focusWasInList, isPlaylist {
            listRefocus += 1
        } else {
            Task { @MainActor in
                try? await Task.sleep(nanoseconds: 120_000_000)
                controlFocus = .play
            }
        }
    }

    private func controlFocusChanged(_ label: String, isFocused: Bool) {
        if isFocused { focusWasInList = false }
    }

    private var shareURL: URL? {
        StationLink.page(slug: station.slug)
    }

    @ViewBuilder
    private var shareButton: some View {
        if shareURL != nil {
            CircleControl(
                icon: "square.and.arrow.up",
                label: "Distribuie",
                size: Self.smallSide,
                onFocusChange: controlFocusChanged
            ) {
                isSharing = true
            }
            .focused($controlFocus, equals: .share)
        }
    }

    private func closeShareSheet() {
        isSharing = false
        controlFocus = .share
    }

    // MARK: - Recent songs

    /// Always renders the header and three rows so the layout doesn't
    /// shift when entries arrive from the API a moment after the view
    /// mounts. Empty slots, and the header while there is nothing under
    /// it, are invisible but reserve their height.
    private var recentSongs: some View {
        // The songs before the one shown above, which the history lists
        // first once it has it.
        let entries = SongTimeline.before(
            shownTitle: station.songTitle,
            artist: station.songArtist,
            in: songHistory.entries(for: station.slug)
        )
        return Group {
            if !entries.isEmpty, maintenance == nil {
                // The times count back from what the listener hears, where
                // the title's clock puts the audio: in the 2 and 5 minute
                // modes a song they have just reached aired minutes ago.
                RecentSongsList(
                    entries: entries,
                    heardNow: heardClock.heardNow(at:),
                    onOpen: { songOnYouTube = $0 }
                )
                .transition(.opacity)
            }
        }
        // The list appears when the history loads (or leaves when the next
        // station has none), with the app's content-change fade.
        .animation(.easeInOut(duration: 0.25), value: entries.isEmpty)
    }

}

/// Where opening a clip in the YouTube app stands.
enum YouTubeOpenStatus {
    case opening
    /// No form of the link opened it: YouTube is not installed, or took
    /// none of them.
    case failed

    var message: String {
        switch self {
        case .opening: "Se deschide în YouTube…"
        case .failed: "Nu am putut deschide YouTube. Instalează aplicația din App Store sau scanează codul QR."
        }
    }
}

/// The player's backdrop: the background picture, dimmed under the
/// controls; until the pictures load, the station's blurred artwork.
private struct PlayerBackdrop<Fallback: View>: View {
    @ObservedObject var gallery: BackgroundGallery
    let station: Station
    @ViewBuilder let fallback: () -> Fallback

    var body: some View {
        if gallery.current != nil {
            BackgroundPicture(gallery: gallery, fallback: station)
                // As dark as the artwork's backdrop (#383838 at most), so
                // the grey captions keep their contrast.
                .overlay(Color.black.opacity(0.7))
        } else {
            fallback()
        }
    }
}


/// How long before the moment heard a song started, as "Melodii recente"
/// says it: "acum", "acum 5 min", then hours and days spelled out as on
/// Android TV — "acum 1 oră", "acum 3 ore", "acum 2 zile" — with "de"
/// from 20 on ("acum 20 de ore"). They read "2h" and "3z", and "z" is no
/// Romanian unit.
enum SongAge {
    static func phrase(startedAt start: Date, heardNow: Date) -> String {
        let minutes = Int(heardNow.timeIntervalSince(start)) / 60
        if minutes < 1 { return "acum" }
        if minutes < 60 { return "acum \(minutes) min" }
        let hours = minutes / 60
        if hours < 24 {
            return "acum "
                + RomanianCount.phrase(hours, one: "oră", many: "ore")
        }
        return "acum "
            + RomanianCount.phrase(hours / 24, one: "zi", many: "zile")
    }
}

// MARK: - Connection status

private extension AudioPlayer {
    /// What a `.connecting` state tells the listener. After every stream
    /// failed, the engine waits before the next round (`isRetrying`):
    /// saying so explains why the spinner lasts longer than a connection.
    var connectingMessage: String {
        isRetrying ? "Încercăm din nou…" : "Se conectează…"
    }
}

// MARK: - VOD progress

/// Slim progress track with elapsed / total labels. Shared by the playlist
/// audio column and the video overlay for on-demand items.
struct VodProgressBar: View {
    let position: Double
    let duration: Double
    /// In focus as a scrubber (`VodScrubber`): a large white dot at the
    /// position, in a soft glow of light; the track keeps its size.
    var isFocused = false
    /// The remote moves the head: its time rides under it, as in Apple's
    /// player, instead of standing at the start of the bar.
    var isScrubbing = false
    /// The times beside the bar, on its line, not under it: the station
    /// page's band keeps a radio's height. The time on the left follows
    /// the head while the remote moves it.
    var isInline = false

    private static let dotSide: CGFloat = 36
    private static let glowSide: CGFloat = 84
    /// Room the riding time keeps from the bar's ends and the length.
    private static let ridingLabelHalf: CGFloat = 44

    private var fraction: Double {
        guard duration > 0 else { return 0 }
        return min(1, max(0, position / duration))
    }

    var body: some View {
        if isInline { inline } else { stacked }
    }

    private var inline: some View {
        HStack(spacing: 18) {
            Text(PlaybackTime.format(position))
            track
            Text(duration > 0 ? PlaybackTime.format(duration) : "–:––")
        }
        .font(.system(size: 22, weight: .medium))
        .foregroundStyle(isFocused ? Theme.textPrimary : Theme.textSecondary)
        .monospacedDigit()
        .animation(.spring(response: 0.28, dampingFraction: 0.72), value: isFocused)
    }

    private var track: some View {
        GeometryReader { geo in
            ZStack(alignment: .leading) {
                Capsule().fill(Color.white.opacity(0.22))
                    .frame(height: Self.trackHeight)
                Capsule()
                    .fill(Theme.primary)
                    .frame(width: max(6, geo.size.width * fraction), height: Self.trackHeight)
                focusDot
                    .offset(x: geo.size.width * fraction - Self.glowSide / 2)
            }
            .frame(height: geo.size.height)
        }
        // The dot's box: nothing around the track moves when it shows.
        .frame(height: Self.dotSide)
    }

    private var stacked: some View {
        VStack(alignment: .leading, spacing: 4) {
            track
            HStack {
                Text(PlaybackTime.format(position))
                    .opacity(isScrubbing ? 0 : 1)
                Spacer()
                // Until the clip says how long it is.
                Text(duration > 0 ? PlaybackTime.format(duration) : "–:––")
                    .opacity(isScrubbing && fraction > 0.8 ? 0 : 1)
            }
            .overlay { if isScrubbing { ridingTime } }
            .font(.system(size: 18, weight: .medium))
            .foregroundStyle(isFocused ? Theme.textPrimary : Theme.textSecondary)
            .monospacedDigit()
        }
        .frame(maxWidth: 640)
        .animation(.spring(response: 0.28, dampingFraction: 0.72),
                   value: isFocused)
    }

    private static let trackHeight: CGFloat = 8

    /// The head's time, under the head, kept inside the bar.
    private var ridingTime: some View {
        GeometryReader { geo in
            let half = Self.ridingLabelHalf
            let x = min(max(half, geo.size.width * fraction), geo.size.width - half)
            Text(PlaybackTime.format(position))
                .foregroundStyle(Theme.textPrimary)
                .fixedSize()
                .position(x: x, y: geo.size.height / 2)
        }
    }

    /// The dot in focus, in a soft light around it that says the bar holds
    /// the focus, as tvOS lights what it focuses.
    private var focusDot: some View {
        ZStack {
            Circle()
                .fill(RadialGradient(
                    colors: [.white.opacity(0.45), .white.opacity(0)],
                    center: .center, startRadius: Self.dotSide / 2,
                    endRadius: Self.glowSide / 2
                ))
            Circle()
                .fill(.white)
                .frame(width: Self.dotSide, height: Self.dotSide)
                .shadow(color: .black.opacity(0.35), radius: 8, y: 2)
        }
        .frame(width: Self.glowSide, height: Self.glowSide)
        .scaleEffect(isFocused ? 1 : 0.2)
        .opacity(isFocused ? 1 : 0)
        .allowsHitTesting(false)
    }
}

/// "+30 s" or "−20 s" (past a minute "+1:20"): a jump through a clip.
enum SeekJump {
    static func text(_ seconds: Double) -> String {
        let whole = Int(seconds.magnitude.rounded())
        let sign = seconds < 0 ? "−" : "+"
        guard whole >= 60 else { return "\(sign)\(whole) s" }
        return sign + PlaybackTime.format(Double(whole))
    }
}

/// The progress bar as a control, as in Apple's player: in focus, the
/// thumb sliding on the remote's touch surface moves the head with it (or
/// finely, circling) and lifting it seeks there; a click on the left or
/// right edge jumps 10 s, held it runs on; a press plays or pauses, or,
/// while the head moves, seeks there.
struct VodScrubber: View {
    let position: Double
    let duration: Double
    /// On one line, as tall as the station page's artist line
    /// (`VodProgressBar.isInline`).
    var isInline = false
    /// Where the clip goes once the remote lets go of the head.
    let onSeek: (Double) -> Void
    let onPress: () -> Void
    var onFocusChange: (Bool) -> Void = { _ in }
    /// The remote starts (true) or stops moving the head.
    var onScrubbingChange: (Bool) -> Void = { _ in }
    /// The head moved while the remote holds it: a paused video shows the
    /// frame there.
    var onPreview: (Double) -> Void = { _ in }

    static let step: Double = HoldScrub.jump

    @FocusState private var isFocused: Bool
    @State private var scrub = ScrubState()

    var body: some View {
        VodProgressBar(
            position: scrub.target ?? position,
            duration: duration,
            isFocused: isFocused,
            isScrubbing: scrub.isScrubbing,
            isInline: isInline
        )
        .focusable()
        .focused($isFocused)
        .background(
            RemoteScrubbing(isActive: isFocused && duration > 0, onInput: apply)
        )
        .onTapGesture(perform: pressed)
        .onChange(of: isFocused) { _, focused in
            if !focused { seek(to: scrub.commit()) }
            onFocusChange(focused)
        }
        .onChange(of: scrub.isScrubbing) { _, scrubbing in onScrubbingChange(scrubbing) }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Poziția în clip")
        .accessibilityValue(
            "\(PlaybackTime.format(position)) din \(PlaybackTime.format(duration))"
        )
        .accessibilityAdjustableAction { direction in
            switch direction {
            case .increment: seek(to: position + Self.step)
            case .decrement: seek(to: position - Self.step)
            @unknown default: break
            }
        }
    }

    private func apply(_ input: RemoteScrubInput) {
        if let seekTo = scrub.apply(input, position: position, duration: duration) {
            seek(to: seekTo)
        } else if let target = scrub.target {
            onPreview(target)
        }
    }

    /// A click on the touch surface while the head moves seeks there, as
    /// in Apple's player; otherwise it plays or pauses.
    private func pressed() {
        if scrub.isScrubbing {
            seek(to: scrub.commit())
        } else {
            onPress()
        }
    }

    private func seek(to seconds: Double?) {
        // Nothing to seek until the clip says how long it is.
        guard let seconds, duration > 0 else { return }
        onSeek(min(max(0, seconds), duration))
    }
}

/// Formats a duration in seconds as `m:ss` (or `h:mm:ss` past an hour).
enum PlaybackTime {
    static func format(_ seconds: Double) -> String {
        guard seconds.isFinite, seconds >= 0 else { return "0:00" }
        let total = Int(seconds.rounded())
        let hours = total / 3600
        let minutes = (total % 3600) / 60
        let secs = total % 60
        if hours > 0 {
            return String(format: "%d:%02d:%02d", hours, minutes, secs)
        }
        return String(format: "%d:%02d", minutes, secs)
    }
}

// MARK: - Video Now Playing

/// Full-bleed video surface with a self-managing, auto-hiding control
/// overlay — the standard tvOS video idiom. Used for TV stations (live
/// video) and playlist video items (VOD). The overlay fades out after ~4s
/// of inactivity and reappears on any remote interaction.
private struct VideoNowPlaying: View {
    let station: Station
    @ObservedObject var player: AudioPlayer
    @Binding var listCarriesFocus: Bool
    let isFavorite: Bool
    let onBack: () -> Void
    let onToggleFavorite: () -> Void
    let onPrevStation: () -> Void
    let onNextStation: () -> Void

    @State private var overlayVisible = true
    @State private var hideTask: Task<Void, Never>?
    /// The jump that Left or Right made while the controls were hidden
    /// (-20 after two Lefts), shown with the progress for a moment.
    @State private var seekJump: Double?
    @State private var seekJumpTask: Task<Void, Never>?
    /// The remote moving through the clip with the controls hidden, and
    /// where the clip was when it started.
    @State private var hiddenScrub = ScrubState()
    @State private var hiddenScrubStart: Double = 0
    /// The remote moves the head of the controls' progress bar: the
    /// controls stay up until it lets go.
    @State private var isScrubbing = false
    /// The parts of the controls that hold the focus: none while a
    /// long-press menu is open, which keeps the controls up.
    @State private var focusHolders: Set<String> = []
    @State private var backReachable = false
    /// Whether the playlist's items held the focus last: the controls
    /// come back with the focus there, on the item that plays.
    @State private var lastFocusInList = false
    @State private var listRefocus = 0

    /// The two targets we seat focus on programmatically. Other controls
    /// take focus through normal D-pad navigation.
    private enum Focusable: Hashable { case catcher, back, play }
    @FocusState private var focus: Focusable?

    private var isPlaylist: Bool { station.kind == .playlist }
    private var isVOD: Bool { player.vodDuration > 0 }

    var body: some View {
        ZStack {
            Color.black.ignoresSafeArea()
            VideoSurfaceView(player: player.avPlayer)
                .ignoresSafeArea()

            if player.isConnecting {
                connectingOverlay
            }

            if overlayVisible {
                overlay
                    .transition(.opacity)
            } else {
                // Invisible focusable catcher: the first remote interaction
                // while controls are hidden brings them back, but in a clip
                // the remote moves through it, as in Apple's player: Left
                // and Right jump 10 s (held, they run on), and the thumb
                // sliding on the touch surface moves with it.
                Color.clear
                    .contentShape(Rectangle())
                    .focusable(true)
                    .focused($focus, equals: .catcher)
                    .background(
                        RemoteScrubbing(
                            isActive: focus == .catcher && isVOD,
                            onInput: hiddenScrubInput
                        )
                    )
                    .onMoveCommand(perform: catcherMove)
                    .onTapGesture(perform: catcherPressed)
                NowPlayingFlash(station: station, player: player)
                if let shownJump {
                    SeekJumpBadge(
                        jump: shownJump,
                        position: hiddenScrub.target ?? player.vodPosition,
                        duration: player.vodDuration
                    )
                    .transition(.opacity)
                }
            }
        }
        .animation(.easeInOut(duration: 0.3), value: overlayVisible)
        .animation(.easeInOut(duration: 0.25), value: shownJump == nil)
        .onPlayPauseCommand {
            player.togglePlayPause()
            reveal()
        }
        .onExitCommand(perform: onBack)
        .onAppear {
            seatPlayFocus()
            scheduleHide()
        }
        .onChange(of: overlayVisible) { _, visible in
            if visible {
                // A scrub cut short by the controls coming back lands.
                if let seekTo = hiddenScrub.commit() { player.seek(to: seekTo) }
                seekJump = nil
                seatPlayFocus()
                scheduleHide()
            } else {
                hideTask?.cancel()
                focusHolders = []
                focus = .catcher
            }
        }
        // Any focus move onto a `focus`-bound target (back / play) resets
        // the idle countdown; the icon controls do the same via their own
        // `onFocusChange` closures.
        .onChange(of: focus) { _, newValue in
            if overlayVisible, newValue != nil { scheduleHide() }
        }
        .onDisappear {
            hideTask?.cancel()
            seekJumpTask?.cancel()
        }
    }

    // MARK: overlay chrome

    private var overlay: some View {
        VStack {
            HStack(alignment: .center) {
                backButton
                Spacer()
                if station.kind == .tv {
                    livePill
                } else if player.playlistCount > 0 {
                    countPill
                }
            }
            .padding(Theme.Spacing.lg)

            Spacer()

            VStack(alignment: .leading, spacing: Theme.Spacing.md) {
                Text(station.title.uppercased())
                    .font(.system(size: 20, weight: .bold))
                    .tracking(2)
                    .foregroundStyle(Theme.textSecondary)
                Text(currentTitle)
                    .font(.system(size: 40, weight: .heavy))
                    .foregroundStyle(.white)
                    .lineLimit(2)
                controls
                    .padding(.top, Theme.Spacing.sm)
                // Under the buttons: down from them, then on to the list.
                // In place from the start in a playlist, so nothing moves
                // when the clip says how long it is.
                if isPlaylist {
                    VodScrubber(
                        position: player.vodPosition,
                        duration: player.vodDuration,
                        onSeek: { seconds in
                            player.seek(to: seconds)
                            scheduleHide()
                        },
                        onPress: {
                            player.togglePlayPause()
                            scheduleHide()
                        },
                        onFocusChange: { focused in
                            holdsFocus("scrubber", focused)
                        },
                        onScrubbingChange: scrubbingChanged,
                        onPreview: previewFrame
                    )
                }
                if isPlaylist, player.playlistCount > 1 {
                    PlaylistItemsList(
                        stationId: station.id,
                        items: player.playlistItems,
                        currentIndex: player.playlistIndex,
                        isPlaying: player.wantsToPlay,
                        // Most of the screen stays the video's.
                        visibleRows: 3.5,
                        onPlay: { index in
                            player.playItem(at: index)
                            scheduleHide()
                        },
                        onRestart: {
                            player.seek(to: 0)
                            scheduleHide()
                        },
                        onPrevStation: onPrevStation,
                        onNextStation: onNextStation,
                        onFocusMove: { scheduleHide() },
                        onHoldsFocus: { holdsFocus("list", $0) },
                        carriesFocus: $listCarriesFocus,
                        refocus: listRefocus
                    )
                    .frame(maxWidth: 900, alignment: .leading)
                    .padding(.top, Theme.Spacing.sm)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, Theme.Spacing.xxl)
            .padding(.bottom, Theme.Spacing.xl)
            .padding(.top, Theme.Spacing.xxl)
            .background(
                LinearGradient(
                    colors: [.clear, .black.opacity(0.85)],
                    startPoint: .top, endPoint: .bottom
                )
                .ignoresSafeArea()
            )
        }
    }

    private var currentTitle: String {
        if isPlaylist { return player.currentPlaylistItem?.title ?? station.title }
        return station.title
    }

    // Labels as in the audio layout, for VoiceOver: the overlay shows no
    // tooltips.
    private var controls: some View {
        HStack(spacing: CircleControl.gap) {
            // As on a radio's player: a playlist's previous and next go
            // through its items, then on to the station before or after.
            iconControl("backward.fill", label: isPlaylist ? "Anterior" : "Postul anterior") {
                PlaylistStep.previous(player, orStation: onPrevStation)
            }
            .onMoveCommand(perform: goBackButton)

            playControl

            iconControl("forward.fill", label: isPlaylist ? "Următorul" : "Postul următor") {
                PlaylistStep.next(player, orStation: onNextStation)
            }

            iconControl(
                isFavorite ? "heart.fill" : "heart",
                label: isFavorite ? "Elimină din favorite" : "Adaugă la favorite",
                tint: isFavorite ? Theme.primary : Theme.textPrimary
            ) { onToggleFavorite() }

            SubtitlesButton(
                subtitles: player.subtitles,
                onFocusChange: holdsFocus
            )
        }
    }

    private func iconControl(
        _ icon: String,
        label: String,
        tint: Color = Theme.textPrimary,
        action: @escaping () -> Void
    ) -> some View {
        CircleControl(
            icon: icon,
            tint: tint,
            label: label,
            onFocusChange: holdsFocus,
            action: action
        )
    }

    private var playControl: some View {
        CircleControl(
            icon: "play.fill",
            isPrimary: true,
            systemPause: player.wantsToPlay,
            label: player.wantsToPlay ? "Pauză" : "Redă",
            onFocusChange: { _, focused in holdsFocus("play", focused) }
        ) {
            player.togglePlayPause()
            scheduleHide()
        }
        .contextMenu {
            PlayerMenu(
                isFavorite: isFavorite,
                onRestart: isVOD ? { player.seek(to: 0) } : nil,
                onPrevStation: onPrevStation,
                onNextStation: onNextStation,
                onToggleFavorite: onToggleFavorite
            )
        }
        .focused($focus, equals: .play)
    }

    private var backButton: some View {
        BackButton(action: onBack)
        .focused($focus, equals: .back)
        // Up from the buttons does not land on it; Left from the first
        // of them does (`goBackButton`).
        .disabled(!backReachable)
        .onChange(of: focus) { _, newValue in
            if newValue != .back { backReachable = false }
        }
    }

    private func goBackButton(_ direction: MoveCommandDirection) {
        guard direction == .left else { return }
        backReachable = true
        Task { @MainActor in
            try? await Task.sleep(nanoseconds: 30_000_000)
            focus = .back
        }
    }

    private var livePill: some View {
        HStack(spacing: 6) {
            Image(systemName: "dot.radiowaves.left.and.right")
            Text("În direct")
        }
        .font(.system(size: 18, weight: .heavy))
        .foregroundStyle(.white)
        .padding(.horizontal, 14)
        .padding(.vertical, 8)
        .background(Theme.primary, in: Capsule())
    }

    private var countPill: some View {
        Text("\(player.playlistIndex + 1) din \(player.playlistCount)")
            .font(.system(size: 18, weight: .semibold))
            .foregroundStyle(.white)
            .padding(.horizontal, 14)
            .padding(.vertical, 8)
            .background(.black.opacity(0.6), in: Capsule())
    }

    private var connectingOverlay: some View {
        VStack(spacing: Theme.Spacing.md) {
            ProgressView()
                .controlSize(.large)
                .tint(.white)
            Text(player.connectingMessage)
                .font(.system(size: 22))
                .foregroundStyle(.white)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Color.black.opacity(0.3).ignoresSafeArea())
    }

    // MARK: overlay timing

    /// In a clip, Left and Right (clicks or swipes) belong to the remote's
    /// scrubbing (`hiddenScrubInput`): as move commands, a swipe jumped
    /// 10 s at a time.
    private func catcherMove(_ direction: MoveCommandDirection) {
        switch direction {
        case .left where isVOD, .right where isVOD: break
        default: reveal()
        }
    }

    /// A click while the remote moves through the clip seeks there;
    /// otherwise it brings the controls back.
    private func catcherPressed() {
        if hiddenScrub.isScrubbing {
            jumped(to: hiddenScrub.commit())
        } else {
            reveal()
        }
    }

    /// The jump shown over the picture: the ones made, and the one the
    /// remote is making.
    private var shownJump: Double? {
        guard let target = hiddenScrub.target else { return seekJump }
        return (seekJump ?? 0) + target - hiddenScrubStart
    }

    private func hiddenScrubInput(_ input: RemoteScrubInput) {
        if !hiddenScrub.isScrubbing {
            hiddenScrubStart = player.vodPosition
            seekJumpTask?.cancel()
        }
        let seekTo = hiddenScrub.apply(
            input, position: player.vodPosition, duration: player.vodDuration
        )
        if let seekTo {
            jumped(to: seekTo)
        } else if let target = hiddenScrub.target {
            previewFrame(at: target)
        }
    }

    /// Seeks with the controls hidden; quick jumps add up in the badge.
    private func jumped(to seconds: Double?) {
        guard let seconds else { return }
        seekJump = (seekJump ?? 0) + seconds - hiddenScrubStart
        player.seek(to: seconds)
        seekJumpTask?.cancel()
        seekJumpTask = Task { @MainActor in
            try? await Task.sleep(nanoseconds: 1_800_000_000)
            guard !Task.isCancelled else { return }
            seekJump = nil
        }
    }

    /// A paused video shows the frame under the head as it moves; playing,
    /// it plays on until the head is let go (sound in bits otherwise).
    private func previewFrame(at seconds: Double) {
        guard !player.wantsToPlay else { return }
        player.previewSeek(to: seconds)
    }

    private func scrubbingChanged(_ scrubbing: Bool) {
        isScrubbing = scrubbing
        if scrubbing {
            hideTask?.cancel()
        } else {
            scheduleHide()
        }
    }

    /// Bring the overlay back (or, if already showing, just restart the
    /// idle countdown).
    private func reveal() {
        if overlayVisible {
            scheduleHide()
        } else {
            overlayVisible = true   // onChange seats focus + reschedules hide
        }
    }

    /// Seat focus on the play/pause control after a short yield so the
    /// focus engine has registered the freshly-shown nodes.
    private func seatPlayFocus() {
        if lastFocusInList, isPlaylist, player.playlistCount > 1 {
            listRefocus += 1
            return
        }
        Task { @MainActor in
            try? await Task.sleep(nanoseconds: 40_000_000)
            focus = .play
        }
    }

    private func holdsFocus(_ part: String, _ focused: Bool) {
        if focused {
            lastFocusInList = part == "list"
            focusHolders.insert(part)
        } else {
            focusHolders.remove(part)
        }
        scheduleHide()
    }

    /// The controls hide 3 s after the video opens or the last press on
    /// them (the user: "for videos, decrease the time displaying the media
    /// controls to 3s").
    private func scheduleHide() {
        hideTask?.cancel()
        hideTask = Task { @MainActor in
            try? await Task.sleep(for: VideoControls.hideAfter)
            guard !Task.isCancelled else { return }
            // A long-press menu holds the focus, or the remote moves the
            // progress bar's head: wait until it is done.
            guard !isScrubbing, !focusHolders.isEmpty || focus != nil else {
                scheduleHide()
                return
            }
            overlayVisible = false
        }
    }
}

/// What Left or Right did in a clip with the controls hidden: the jump
/// ("+30 s") over a slim progress line at the bottom of the picture.
private struct SeekJumpBadge: View {
    let jump: Double
    let position: Double
    let duration: Double

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Spacing.sm) {
            Spacer()
            Label(jumpText, systemImage: jump < 0 ? "gobackward" : "goforward")
                .font(.system(size: 26, weight: .bold))
                .monospacedDigit()
                .foregroundStyle(.white)
                .padding(.horizontal, 22)
                .padding(.vertical, 12)
                .background(.ultraThinMaterial, in: Capsule())
            VodProgressBar(position: position, duration: duration)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, Theme.Spacing.xxl)
        .padding(.bottom, Theme.Spacing.xl)
        .background(alignment: .bottom) {
            LinearGradient(
                colors: [.clear, .black.opacity(0.6)],
                startPoint: .top, endPoint: .bottom
            )
            .frame(height: 260)
            .ignoresSafeArea()
        }
        .allowsHitTesting(false)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(jumpText)
    }

    private var jumpText: String { SeekJump.text(jump) }
}

/// The play button's click-and-hold menu, as in Apple's apps: the station
/// before or after (in a playlist the buttons beside it move between its
/// items), the favorite, and a clip from its start.
private struct PlayerMenu: View {
    let isFavorite: Bool
    var onRestart: (() -> Void)? = nil
    let onPrevStation: () -> Void
    let onNextStation: () -> Void
    let onToggleFavorite: () -> Void

    var body: some View {
        if let onRestart {
            Button(action: onRestart) {
                Label("Redă de la început", systemImage: "backward.end.fill")
            }
        }
        Button(action: onPrevStation) {
            Label("Postul anterior", systemImage: "chevron.left")
        }
        Button(action: onNextStation) {
            Label("Postul următor", systemImage: "chevron.right")
        }
        Button(action: onToggleFavorite) {
            Label(
                isFavorite ? "Elimină din favorite" : "Adaugă la favorite",
                systemImage: isFavorite ? "heart.slash" : "heart"
            )
        }
    }
}

/// The station after this one, named with its logo: a press tunes it in
/// as the channel key does, on its own page.
/// "Următorul post ›": the station after, named only for VoiceOver.
private struct NextStationButton: View {
    let station: Station
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: 8) {
                Text("Următorul post")
                    .font(.system(size: 22, weight: .semibold))
                Image(systemName: "chevron.right")
                    .font(.system(size: 18, weight: .bold))
            }
            .padding(.vertical, 2)
            .padding(.horizontal, 8)
        }
        .circleButtonStyle()
        // Lighter than the page's other glass, so the way on reads first
        // (the user: "it's a bit lighter").
        .tint(Color.white.opacity(0.3))
        .buttonBorderShape(.capsule)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Următorul post: \(station.title)")
        .accessibilityAddTraits(.isButton)
    }
}

/// The on-screen previous and next of a playlist, as the remote's (see
/// `PlaybackCoordinator`): its items, and past either end the station
/// before or after.
@MainActor
enum PlaylistStep {
    static func next(_ player: AudioPlayer, orStation nextStation: () -> Void) {
        if player.playlistCount > 0, !player.isOnLastPlaylistItem {
            player.nextItem()
        } else {
            nextStation()
        }
    }

    static func previous(_ player: AudioPlayer, orStation previousStation: () -> Void) {
        if player.playlistCount > 0, !player.isOnFirstPlaylistItem {
            player.previousItem()
        } else {
            previousStation()
        }
    }
}

/// How long a video's controls stay without a press.
enum VideoControls {
    static let hideAfter: Duration = .seconds(3)
}
