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

    let onBack: () -> Void
    let onToggleFavorite: () -> Void
    let onPrev: () -> Void
    let onNext: () -> Void

    @State private var isSharing = false
    @State private var youTubeStatus: YouTubeOpenStatus?
    /// Left or right in a playlist's list moved to another station; its
    /// list takes the focus (see `PlaylistItemsList.carriesFocus`).
    @State private var listCarriesFocus = false
    /// The YouTube clip the QR code opens on the phone: the one focused
    /// last, else the first.
    @State private var phoneClip: PlaylistItem?
    @State private var focusedAction: String?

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
        /// The Share button, which gets focus back when the share sheet
        /// closes: left to itself, the focus engine picked the back button
        /// in the top-left corner.
        case share
    }
    @FocusState private var controlFocus: ControlFocus?

    /// Drives the live playlist sync: poll only while this screen is
    /// visible AND the scene is active.
    @Environment(\.scenePhase) private var scenePhase

    /// Sizes the backdrop's picture as the artwork's (see
    /// `backgroundArtwork`).
    @Environment(\.displayScale) private var displayScale

    var body: some View {
        ZStack {
            if player.playlistDepleted {
                // A live sync removed every playable item mid-session.
                unavailableLayout(
                    icon: "rectangle.on.rectangle.slash",
                    message: "Playlistul nu mai conține nimic de redat. Conținutul a fost actualizat între timp — încearcă din nou mai târziu.",
                    phoneURL: nil
                )
            } else if station.hasOnlyUnplayableItems
                        && player.currentPlaylistItem == nil {
                // Playlist whose entries (YouTube clips/playlists or
                // unknown types) can't be embedded on tvOS. Explain
                // rather than showing a broken player. (Cleared
                // automatically if a live sync brings playable items
                // and playback starts.)
                unavailableLayout(
                    icon: "play.rectangle.on.rectangle",
                    message: "Clipurile YouTube nu pot fi redate aici. Alege unul ca să-l deschizi în aplicația YouTube, sau scanează codul cu telefonul.",
                    phoneURL: shareURL,
                    youTubeItems: youTubeItems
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
        // Live playlist sync lifecycle: poll every 5s while this screen
        // shows a playlist station and the scene is active; stop on
        // disappear, backgrounding, or navigating to another station.
        .onAppear { startPlaylistSyncIfNeeded() }
        .onDisappear { player.stopPlaylistSync() }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active {
                startPlaylistSyncIfNeeded()
            } else {
                player.stopPlaylistSync()
            }
        }
        .onChange(of: station.id) { _, _ in
            // Prev/next can swap the station under this mounted view —
            // restart (or stop) the poller to match the new kind.
            player.stopPlaylistSync()
            startPlaylistSyncIfNeeded()
            // A radio has no list to take the focus carried to it.
            if station.kind != .playlist { listCarriesFocus = false }
        }
    }

    /// Start polling only when the visible station is a playlist and the
    /// scene is active. `startPlaylistSync` itself is double-start safe.
    private func startPlaylistSyncIfNeeded() {
        guard station.kind == .playlist, scenePhase == .active else { return }
        player.startPlaylistSync()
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

            // Main content — artwork + metadata centered.
            HStack(alignment: .center, spacing: Theme.Spacing.xxl) {
                artwork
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
            .padding(.top, 100)   // leave room for the back button row
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .center)

            // The back button in the top-left corner, reached only by
            // Left from the first button (see `backButton`).
            VStack {
                HStack(alignment: .center) {
                    backButton
                    Spacer()
                }
                .focusSection()
                Spacer()
            }
            .padding(Theme.Spacing.lg)
            // The share sheet keeps focus: Up from its button would
            // otherwise land on the back button behind it.
            .disabled(isSharing)

            if isSharing, let url = shareURL {
                ShareSheet(
                    stationTitle: station.title,
                    url: url,
                    onDismiss: closeShareSheet
                )
                .transition(.opacity)
            }

            IdleOverlay(
                delay: ambient.playerIdleDelay,
                isEnabled: !isSharing,
                startsShowing: opensResting
            ) {
                AmbientView(station: station, player: player, gallery: gallery)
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
    /// phone (`phoneURL`), where YouTube plays. Left and right still move
    /// to the station before or after, so a run through the playlists
    /// does not stop here.
    private func unavailableLayout(
        icon: String,
        message: String,
        phoneURL: URL?,
        youTubeItems: [PlaylistItem] = []
    ) -> some View {
        ZStack {
            Theme.background.ignoresSafeArea()
            backgroundArtwork.ignoresSafeArea()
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
            .padding(Theme.Spacing.xxl)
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
            if !youTubeItems.isEmpty {
                PlaylistItemsList(
                    heading: "Clipuri",
                    stationId: station.id,
                    items: youTubeItems,
                    currentIndex: -1,
                    isPlaying: false,
                    visibleRows: 3.5,
                    onPlay: { openInYouTube(youTubeItems[$0]) },
                    playLabel: "Deschide în YouTube",
                    playSymbol: "arrow.up.forward.app",
                    onPrevStation: onPrev,
                    onNextStation: onNext,
                    onFocusItem: { phoneClip = $0 },
                    carriesFocus: $listCarriesFocus
                )
                youTubeStatusLine
            }
            Button(action: onBack) {
                // The `.card` label has almost no padding of its own: a
                // short string sat cramped against its focused edges.
                Label("Înapoi la posturi", systemImage: "chevron.left")
                    .font(.system(size: 26, weight: .semibold))
                    .padding(.horizontal, Theme.Spacing.xl)
                    .padding(.vertical, Theme.Spacing.md)
            }
            .buttonStyle(.card)
            .onMoveCommand { direction in
                switch direction {
                case .left: onPrev()
                case .right: onNext()
                default: break
                }
            }
            .padding(.top, Theme.Spacing.md)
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
    /// Up from the buttons does not land on the back button: Left from the
    /// first of them does (`leadsBack`), as Right from the home screen's
    /// last button reaches Settings.
    @State private var backReachable = false

    private var backButton: some View {
        Button(action: onBack) {
            PlayerBackLabel(title: "Înapoi la posturi", isFocused: backButtonFocused)
        }
        .buttonStyle(OwnFocusButtonStyle())
        .focused($backButtonFocused)
        .disabled(!backReachable)
        .onChange(of: backButtonFocused) { _, focused in
            if !focused { backReachable = false }
        }
    }

    /// Left from the first button of the row moves to the back button.
    private func goBackButton(_ direction: MoveCommandDirection) {
        guard direction == .left else { return }
        backReachable = true
        Task { @MainActor in
            // Enabled first: the focus engine must see it before it can
            // take the focus.
            try? await Task.sleep(nanoseconds: 30_000_000)
            backButtonFocused = true
        }
    }

    /// Square artwork slot shared by both branches of `artwork`, so a
    /// playlist item's cover and a station logo occupy the same space.
    private static let artworkSide: CGFloat = 460
    private static let artworkCornerRadius: CGFloat = 28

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
                    )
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
        VStack(alignment: .leading, spacing: Theme.Spacing.lg) {
            // Room for the tallest song, two title lines and an artist,
            // with the song at its top: the station line and the title's
            // first line stay where they are whatever comes next, one
            // title line or two, an artist or none, the station's name
            // until its song arrives, and the controls under the room keep
            // their place. With the song at the bottom of the room, the
            // station line and the title jumped by up to 108 pt at such
            // changes, as when a tune-in showed the station's name and its
            // song a moment later.
            ZStack(alignment: .topLeading) {
                stationAndSong(title: "\n", artist: " ", namesStation: true)
                    .hidden()
                    .accessibilityHidden(true)
                stationAndSong(
                    title: displaySongTitle,
                    artist: station.songArtist,
                    namesStation: hasSong
                )
                // Added to the last block rather than laid over it while
                // the two cross (see `compositingGroup` below): what both
                // show, as the station line between two songs of a
                // station, stays as it is through the fade. Two layers at
                // half opacity dimmed it by a quarter halfway, a blink.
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
            // The app's content-change fade.
            .animation(.easeInOut(duration: 0.25), value: shownSong)

            // 32 pt under the room, which only the longest songs fill.
            controls
                .padding(.top, Theme.Spacing.sm)

            statusLine

            recentSongs
        }
        // Cap the column so giant station logos / song titles don't push
        // the controls off screen.
        .frame(maxWidth: 900, alignment: .leading)
    }

    /// The station line over the song title (two lines at most) and its
    /// artist.
    private func stationAndSong(
        title: String,
        artist: String,
        namesStation: Bool
    ) -> some View {
        // The station line close over the title, one heading: 24 pt
        // apart, the two read as separate blocks.
        VStack(alignment: .leading, spacing: 12) {
            stationLine(namesStation: namesStation)
            VStack(alignment: .leading, spacing: 8) {
                Text(title)
                    .font(.system(size: 56, weight: .heavy))
                    .foregroundStyle(Theme.textPrimary)
                    .lineLimit(2)
                if !artist.isEmpty {
                    Text(artist)
                        .font(.system(size: 28))
                        .foregroundStyle(Theme.textSecondary)
                        .lineLimit(1)
                }
            }
        }
    }

    // MARK: - Playlist audio column

    private var playlistMetadataAndControls: some View {
        VStack(alignment: .leading, spacing: Theme.Spacing.lg) {
            HStack(spacing: Theme.Spacing.md) {
                PlayingBars(isPlaying: player.isPlaying, height: 20)
                Text(station.title.uppercased())
                    .font(.system(size: 20, weight: .bold))
                    .tracking(2)
                    .foregroundStyle(Theme.textSecondary)
                if player.playlistCount > 0 {
                    Text("\(player.playlistIndex + 1) / \(player.playlistCount)")
                        .font(.system(size: 18, weight: .semibold))
                        .foregroundStyle(.white)
                        .padding(.horizontal, 12)
                        .padding(.vertical, 4)
                        .background(Theme.primary, in: Capsule())
                }
            }

            Text(player.currentPlaylistItem?.title ?? station.title)
                .font(.system(size: 52, weight: .heavy))
                .foregroundStyle(Theme.textPrimary)
                // Two lines leave the room under the controls to the list.
                .lineLimit(2)

            playlistControls
                .padding(.top, Theme.Spacing.sm)

            // Under the buttons: down from them, then on to the list.
            if player.vodDuration > 0 {
                VodScrubber(
                    position: player.vodPosition,
                    duration: player.vodDuration,
                    onSeek: player.seek(by:),
                    onPress: player.togglePlayPause
                )
            }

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
                    carriesFocus: $listCarriesFocus
                )
            }
        }
        .frame(maxWidth: 900, alignment: .leading)
    }

    private var playlistControls: some View {
        HStack(alignment: .top, spacing: Theme.Spacing.sm) {
            labeled("Înapoi 10s") {
                CircleControl(
                    icon: "gobackward.10",
                    label: "Înapoi 10s",
                    onFocusChange: controlFocusChanged
                ) { player.seek(by: -10) }
                .onMoveCommand(perform: goBackButton)
            }
            labeled(playPauseLabel) {
                CircleControl(
                    icon: "play.fill",
                    isPrimary: true,
                    systemPause: player.wantsToPlay,
                    label: playPauseLabel,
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
            }
            labeled("Înainte 10s") {
                CircleControl(
                    icon: "goforward.10",
                    label: "Înainte 10s",
                    onFocusChange: controlFocusChanged
                ) { player.seek(by: 10) }
            }
            labeled(isFavorite ? "Elimină din favorite" : "Adaugă la favorite") {
                CircleControl(
                    icon: isFavorite ? "heart.fill" : "heart",
                    tint: isFavorite ? Theme.primary : Theme.textPrimary,
                    label: isFavorite ? "Elimină din favorite" : "Adaugă la favorite",
                    onFocusChange: controlFocusChanged
                ) { onToggleFavorite() }
            }
        }
    }

    /// The station's name, listeners and rating. Without a song the title
    /// under the line is the station's name, so the line leaves it out
    /// rather than say it twice (`namesStation`); its height stays, so the
    /// title does not move when a song arrives.
    private func stationLine(namesStation: Bool) -> some View {
        ZStack(alignment: .leading) {
            // The height of the listener count, the line's tallest text,
            // also when the line holds nothing: a station without
            // listeners or reviews shows none before its song.
            Text(" ")
                .font(.system(size: 21))
                .hidden()
                .accessibilityHidden(true)
            stationLineItems(namesStation: namesStation)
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

    private func stationLineItems(namesStation: Bool) -> some View {
        HStack(spacing: Theme.Spacing.md) {
            PlayingBars(isPlaying: player.isPlaying, height: 20)
            if namesStation {
                Text(station.title.uppercased())
                    .font(.system(size: 20, weight: .bold))
                    .tracking(2)
                    .foregroundStyle(Theme.textSecondary)
            }
            if let listeners = station.totalListeners, listeners > 0 {
                HStack(spacing: 6) {
                    Image(systemName: "headphones")
                    // A new count rolls in place, as the rest of the screen
                    // eases its changes. With proportional digits 74 to 73
                    // was narrower, and the stars after it moved.
                    Text("\(listeners)")
                        .monospacedDigit()
                        .contentTransition(.numericText(value: Double(listeners)))
                }
                .font(.system(size: 21))
                .foregroundStyle(Theme.textSecondary)
                // One element: the icon alone read as "Audiobook".
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(
                    RomanianCount.phrase(
                        listeners, one: "ascultător", many: "ascultători"
                    )
                )
            }
            if station.averageRating > 0 {
                RatingStars(
                    rating: station.averageRating,
                    count: station.reviewCount,
                    size: 21
                )
            }
        }
        // Over the whole line: a count that gains or loses a digit (99 to
        // 100) moves the stars, which then slide as it rolls. Eased with
        // the count only, they jumped in one frame, and 100 to 99 drew its
        // last 0 against the first star.
        .animation(.easeInOut(duration: 0.25), value: station.totalListeners)
    }

    /// Fixed-height status line that surfaces the connection spinner (or
    /// the wait before another try once every stream failed) or the
    /// stream error. Action labels are no longer rendered here — each
    /// button shows its own label directly below it (see `controls`),
    /// which puts the descriptor right under the user's focused target.
    private var statusLine: some View {
        HStack(spacing: 10) {
            switch player.state {
            case .connecting:
                ProgressView()
                    .controlSize(.small)
                    .tint(Theme.textSecondary)
                Text(player.connectingMessage)
                    .foregroundStyle(Theme.textSecondary)
            case .failed(let message):
                Image(systemName: "exclamationmark.triangle.fill")
                    .foregroundStyle(.yellow)
                Text(message)
                    .foregroundStyle(Color.red.opacity(0.9))
                    .lineLimit(1)
            case .idle, .playing, .paused:
                // Reserve the row's vertical space even when idle so
                // transitions to .connecting / .failed don't push the
                // recent-songs list down.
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

    private var hasSong: Bool { !station.songTitle.isEmpty }

    /// The song title; without a song, the station's name.
    private var displaySongTitle: String {
        hasSong ? station.songTitle : station.title
    }

    /// What the song block shows, to fade from one to the next.
    private var shownSong: [String] {
        [station.slug, displaySongTitle, station.songArtist]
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
        let favorite = isFavorite
            ? "Elimină din favorite"
            : "Adaugă la favorite"
        // By their lower edges: the groups with a name over them are
        // taller, and the buttons stand in one line.
        return HStack(alignment: .bottom, spacing: Self.groupGap) {
            controlGroup {
                labeled("Postul anterior") {
                    CircleControl(
                        icon: "backward.fill",
                        label: "Postul anterior",
                        onFocusChange: controlFocusChanged,
                        action: onPrev
                    )
                    .onMoveCommand(perform: goBackButton)
                }
                labeled(playPauseLabel) {
                    CircleControl(
                        icon: "play.fill",
                        isPrimary: true,
                        systemPause: player.wantsToPlay,
                        label: playPauseLabel,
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
                }
                labeled("Postul următor") {
                    CircleControl(
                        icon: "forward.fill",
                        label: "Postul următor",
                        onFocusChange: controlFocusChanged,
                        action: onNext
                    )
                }
            }
            groupDivider
            controlGroup("Piesă") {
                labeled("Apreciază") {
                    CircleControl(
                        icon: liked ? "hand.thumbsup.fill" : "hand.thumbsup",
                        tint: liked ? Theme.primary : Theme.textPrimary,
                        isSelected: liked,
                        label: "Apreciază",
                        onFocusChange: controlFocusChanged
                    ) {
                        songRatings.press(.liked, for: station)
                    }
                }
                labeled("Nu îmi place") {
                    CircleControl(
                        icon: disliked
                            ? "hand.thumbsdown.fill"
                            : "hand.thumbsdown",
                        tint: disliked ? Theme.primary : Theme.textPrimary,
                        isSelected: disliked,
                        label: "Nu îmi place",
                        onFocusChange: controlFocusChanged
                    ) {
                        songRatings.press(.disliked, for: station)
                    }
                }
            }
            groupDivider
            controlGroup("Post") {
                labeled(favorite) {
                    CircleControl(
                        icon: isFavorite ? "heart.fill" : "heart",
                        tint: isFavorite ? Theme.primary : Theme.textPrimary,
                        label: favorite,
                        onFocusChange: controlFocusChanged
                    ) {
                        onToggleFavorite()
                    }
                }
                if shareURL != nil {
                    labeled("Distribuie") {
                        shareButton
                    }
                }
            }
        }
    }

    /// Buttons that belong together, close to one another, under what
    /// they are about (none for playback, which needs no name).
    private func controlGroup<Content: View>(
        _ name: String? = nil,
        @ViewBuilder content: () -> Content
    ) -> some View {
        VStack(spacing: 10) {
            if let name {
                Text(name.uppercased())
                    .font(.system(size: 16, weight: .bold))
                    .tracking(1.6)
                    .foregroundStyle(Theme.textSecondary)
                    // The group says it for VoiceOver.
                    .accessibilityHidden(true)
            }
            // Tight, so a group reads as one cluster.
            HStack(alignment: .top, spacing: Theme.Spacing.sm) {
                content()
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityLabel(name ?? "Redare")
    }

    /// A thin line between two groups, at the height of the buttons'
    /// middle.
    private var groupDivider: some View {
        Rectangle()
            .fill(Color.white.opacity(0.18))
            .frame(width: 2, height: Self.dividerHeight)
            .padding(
                .bottom,
                Self.labelGap + Self.labelHeight
                    + (Self.controlSide - Self.dividerHeight) / 2
            )
            .accessibilityHidden(true)
    }

    private static let controlSide = CircleControl.side
    /// Between a button and the room for its name, and that room.
    private static let labelGap: CGFloat = 12
    private static let labelHeight: CGFloat = 24
    private static let dividerHeight: CGFloat = 40
    /// Between a group and the line next to it.
    private static let groupGap: CGFloat = 22

    /// Stacks a `CircleControl` over a fixed-height label slot. The
    /// column's layout width is pinned to the button width so the
    /// HStack stays a tight playback cluster, while `.fixedSize` lets
    /// the label render at its full natural width — overflowing the
    /// column into the spacing — so longer descriptors like "Elimină
    /// din favorite" never truncate. Only one label is visible at a
    /// time, so the visual overflow doesn't clash with neighbors.
    @ViewBuilder
    private func labeled<Content: View>(
        _ label: String,
        @ViewBuilder content: () -> Content
    ) -> some View {
        VStack(spacing: Self.labelGap) {
            content()
            Text(label)
                .font(.system(size: 18, weight: .semibold))
                .foregroundStyle(Theme.textPrimary)
                .lineLimit(1)
                .fixedSize(horizontal: true, vertical: false)
                // The control above carries this name for VoiceOver.
                .accessibilityHidden(true)
                .opacity(focusedAction == label ? 1 : 0)
                .animation(.easeInOut(duration: 0.18), value: focusedAction)
                .frame(height: Self.labelHeight, alignment: .top)
        }
        .frame(width: Self.controlSide)
    }

    /// Shows the label of the control that took focus, and hides it once
    /// focus leaves the row (for the back button or the share sheet)
    /// instead of leaving the last control's label up.
    private func controlFocusChanged(_ label: String, isFocused: Bool) {
        if isFocused {
            focusedAction = label
        } else {
            // The focus engine reports the loss and the next control's
            // gain together, in either order: look once both are in. Only
            // when no control took over is the label still this one.
            DispatchQueue.main.async {
                if focusedAction == label { focusedAction = nil }
            }
        }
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
        let hasEntries = !entries.isEmpty
        return VStack(alignment: .leading, spacing: Theme.Spacing.sm) {
            Text("Melodii recente")
                .font(.system(size: 22, weight: .bold))
                .foregroundStyle(Theme.textSecondary)
                .opacity(hasEntries ? 1 : 0)
                .accessibilityHidden(!hasEntries)
            // Drawn again as the minutes pass, not only when a sync or a
            // song changes the screen: the times ran up to a minute late.
            TimelineView(.periodic(from: .now, by: Self.songAgeRefresh)) {
                context in
                // The times count back from what the listener hears, where
                // the title's clock puts the audio: in the 2 and 5 minute
                // modes a song they have just reached aired minutes ago, and
                // read "acum 2 min" against the wall clock, connecting and
                // paused included.
                let heardNow = heardClock.heardNow(at: context.date)
                VStack(alignment: .leading, spacing: Theme.Spacing.sm) {
                    ForEach(0..<3, id: \.self) { idx in
                        _SongHistoryRow(
                            entry: entries.dropFirst(idx).first,
                            heardNow: heardNow
                        )
                    }
                }
            }
        }
        // The header and the first rows appear together when the history
        // loads (or leave when the next station has none), and each row
        // fades to its new song as the title fades to the next; 250 ms is
        // the app's content-change fade, so they ease in instead of
        // popping.
        .animation(.easeInOut(duration: 0.25), value: entries.map(\.id))
    }

    /// How often "Melodii recente" works its times out again: at most this
    /// late on the minute a time turns.
    private static let songAgeRefresh: TimeInterval = 10
}

/// Where opening a clip in the YouTube app stands.
private enum YouTubeOpenStatus {
    case opening
    /// No form of the link opened it: YouTube is not installed, or took
    /// none of them.
    case failed

    var message: String {
        switch self {
        case .opening: "Se deschide în YouTube…"
        case .failed: "Nu am putut deschide YouTube. Instalează aplicația YouTube din App Store sau scanează codul."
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

/// Single row in the "Melodii recente" list. Renders an empty (but
/// space-reserving) row when `entry` is nil so the layout is stable
/// before the API call completes.
private struct _SongHistoryRow: View {
    let entry: SongEntry?
    /// The broadcast moment the listener hears; the time counts back
    /// from it.
    let heardNow: Date

    @Environment(\.displayScale) private var displayScale

    private static let thumbnailSide: CGFloat = 48

    // The title at tvOS's smallest text style (Caption 2, 23 pt), artist
    // and time just under it in the secondary colour: at 18/16/14 pt and
    // half white they were hard to read from the couch over a light
    // station's backdrop.
    var body: some View {
        HStack(spacing: Theme.Spacing.md) {
            placeholderArt
                .overlay {
                    if let url = entry?.thumbnailUrl.flatMap(URL.init(string:)) {
                        ArtworkImage(urls: [
                            ArtworkURL.sized(
                                url,
                                pixels: Self.thumbnailSide * displayScale
                            ),
                        ])
                    }
                }
                .frame(width: Self.thumbnailSide, height: Self.thumbnailSide)
                .clipShape(RoundedRectangle(cornerRadius: 8))
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(entry?.title ?? " ")
                    .font(.system(size: 23, weight: .semibold))
                    .foregroundStyle(Theme.textPrimary)
                    .lineLimit(1)
                Text(entry?.artist ?? " ")
                    .font(.system(size: 21))
                    .foregroundStyle(Theme.textSecondary)
                    .lineLimit(1)
            }
            Spacer()
            Text(entry.map {
                SongAge.phrase(startedAt: $0.timestamp, heardNow: heardNow)
            } ?? " ")
                .font(.system(size: 21))
                .foregroundStyle(Theme.textSecondary)
        }
        .opacity(entry == nil ? 0 : 1)
        .frame(height: 54)
        // One element per song for VoiceOver: title, artist and time.
        .accessibilityElement(children: .combine)
        .accessibilityHidden(entry == nil)
    }

    private var placeholderArt: some View {
        ZStack {
            RoundedRectangle(cornerRadius: 8)
                .fill(Theme.surfaceVariant)
            Image(systemName: "music.note")
                .foregroundStyle(Theme.textTertiary)
                .font(.system(size: 20))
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

/// A button that is drawn only by its label, for a label that draws its
/// own focus (the back button's pink capsule). `.plain` added tvOS's focus
/// platter, a light rounded rectangle, around that capsule: a second,
/// mismatched focus ring.
private struct OwnFocusButtonStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .opacity(configuration.isPressed ? 0.85 : 1)
    }
}

// MARK: - Connection status

private extension AudioPlayer {
    /// What a `.connecting` state tells the listener. After every stream
    /// failed, the engine waits before the next round (`isRetrying`):
    /// saying so explains why the spinner lasts longer than a connection.
    var connectingMessage: String {
        isRetrying ? "Se reîncearcă…" : "Se conectează…"
    }
}

// MARK: - VOD progress

/// Slim progress track with elapsed / total labels. Shared by the playlist
/// audio column and the video overlay for on-demand items.
struct VodProgressBar: View {
    let position: Double
    let duration: Double
    /// In focus as a scrubber (`VodScrubber`): a thicker track, a knob at
    /// the position and, under it, the time in a bubble.
    var isFocused = false
    /// The jump that Left or Right made a moment ago ("+20 s").
    var jump: Double? = nil

    private static let knobSide: CGFloat = 24
    private static let rowHeight: CGFloat = 44

    @State private var bubbleWidth: CGFloat = 0
    @State private var durationWidth: CGFloat = 0

    private var fraction: Double {
        guard duration > 0 else { return 0 }
        return min(1, max(0, position / duration))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            track
            times
        }
        .frame(maxWidth: 640)
        .animation(.spring(response: 0.28, dampingFraction: 0.72),
                   value: isFocused)
    }

    private var track: some View {
        GeometryReader { geo in
            ZStack(alignment: .leading) {
                Capsule().fill(Color.white.opacity(isFocused ? 0.35 : 0.22))
                Capsule()
                    .fill(Theme.primary)
                    .frame(width: max(6, geo.size.width * fraction))
                Circle()
                    .fill(.white)
                    .frame(width: Self.knobSide, height: Self.knobSide)
                    .shadow(color: .black.opacity(0.4), radius: 6)
                    .offset(x: geo.size.width * fraction - Self.knobSide / 2)
                    .opacity(isFocused ? 1 : 0)
            }
            .frame(height: geo.size.height)
        }
        // The track thickens in place: its box keeps the knob's height,
        // so nothing under it moves.
        .frame(height: isFocused ? 12 : 8)
        .frame(height: Self.knobSide)
    }

    /// The elapsed time on the left and the length on the right; in focus
    /// the elapsed time rides under the knob instead, in a bubble.
    private var times: some View {
        HStack {
            Text(PlaybackTime.format(position))
                .opacity(isFocused ? 0 : 1)
            Spacer()
            Text(PlaybackTime.format(duration))
                .onGeometryChange(for: CGFloat.self) { $0.size.width } action: {
                    durationWidth = $0
                }
        }
        .font(.system(size: 18, weight: .medium))
        .foregroundStyle(Theme.textSecondary)
        .monospacedDigit()
        .frame(height: Self.rowHeight)
        .overlay(alignment: .leading) {
            GeometryReader { geo in
                bubble
                    .fixedSize()
                    .onGeometryChange(for: CGFloat.self) { $0.size.width } action: {
                        bubbleWidth = $0
                    }
                    .position(
                        x: bubbleCenter(in: geo.size.width),
                        y: geo.size.height / 2
                    )
            }
            .opacity(isFocused ? 1 : 0)
        }
    }

    /// Under the knob, but never past the start or over the length.
    private func bubbleCenter(in width: CGFloat) -> CGFloat {
        let half = bubbleWidth / 2
        let lowest = half
        let highest = max(lowest, width - durationWidth - 16 - half)
        return min(max(width * fraction, lowest), highest)
    }

    /// The time, with the arrows that move it, as the remote does.
    private var bubble: some View {
        HStack(spacing: 10) {
            Image(systemName: "chevron.left")
                .font(.system(size: 16, weight: .heavy))
                .foregroundStyle(.black.opacity(0.45))
            Text(PlaybackTime.format(position))
                .font(.system(size: 22, weight: .bold))
                .foregroundStyle(.black)
            if let jump {
                Text(SeekJump.text(jump))
                    .font(.system(size: 20, weight: .bold))
                    .foregroundStyle(Theme.primary)
                    .transition(.opacity)
            }
            Image(systemName: "chevron.right")
                .font(.system(size: 16, weight: .heavy))
                .foregroundStyle(.black.opacity(0.45))
        }
        .monospacedDigit()
        .padding(.horizontal, 16)
        .padding(.vertical, 7)
        .background(.white, in: Capsule())
        .shadow(color: .black.opacity(0.35), radius: 10, y: 4)
        .animation(.easeInOut(duration: 0.2), value: jump == nil)
    }
}

/// "+30 s" or "−20 s": a jump through a clip.
enum SeekJump {
    static func text(_ seconds: Double) -> String {
        let whole = Int(seconds.magnitude.rounded())
        return seconds < 0 ? "−\(whole) s" : "+\(whole) s"
    }
}

/// The progress bar as a control, as in Apple's player: in focus, left
/// and right on the remote jump 10 s back or on (quick presses add up,
/// shown by the time), and a press plays or pauses.
struct VodScrubber: View {
    let position: Double
    let duration: Double
    let onSeek: (Double) -> Void
    let onPress: () -> Void
    var onFocusChange: (Bool) -> Void = { _ in }

    static let step: Double = 10

    @FocusState private var isFocused: Bool
    @State private var jump: Double?
    @State private var jumpReset: Task<Void, Never>?

    var body: some View {
        VodProgressBar(
            position: position,
            duration: duration,
            isFocused: isFocused,
            jump: jump
        )
        .focusable()
        .focused($isFocused)
        .onMoveCommand { direction in
            switch direction {
            case .left: seek(by: -Self.step)
            case .right: seek(by: Self.step)
            default: break
            }
        }
        .onTapGesture(perform: onPress)
        .onChange(of: isFocused) { _, focused in onFocusChange(focused) }
        .onDisappear { jumpReset?.cancel() }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Poziția în clip")
        .accessibilityValue(
            "\(PlaybackTime.format(position)) din \(PlaybackTime.format(duration))"
        )
        .accessibilityAdjustableAction { direction in
            switch direction {
            case .increment: seek(by: Self.step)
            case .decrement: seek(by: -Self.step)
            @unknown default: break
            }
        }
    }

    private func seek(by seconds: Double) {
        onSeek(seconds)
        jump = (jump ?? 0) + seconds
        jumpReset?.cancel()
        jumpReset = Task { @MainActor in
            try? await Task.sleep(nanoseconds: 1_500_000_000)
            guard !Task.isCancelled else { return }
            jump = nil
        }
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
    /// The parts of the controls that hold the focus: none while a
    /// long-press menu is open, which keeps the controls up.
    @State private var focusHolders: Set<String> = []
    @State private var backReachable = false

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
                // while controls are hidden brings them back, but Left and
                // Right in a clip jump 10 s, as in Apple's player.
                Color.clear
                    .contentShape(Rectangle())
                    .focusable(true)
                    .focused($focus, equals: .catcher)
                    .onMoveCommand(perform: catcherMove)
                    .onTapGesture { reveal() }
                if let seekJump {
                    SeekJumpBadge(
                        jump: seekJump,
                        position: player.vodPosition,
                        duration: player.vodDuration
                    )
                    .transition(.opacity)
                }
            }
        }
        .animation(.easeInOut(duration: 0.3), value: overlayVisible)
        .animation(.easeInOut(duration: 0.25), value: seekJump == nil)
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
                if isVOD {
                    VodScrubber(
                        position: player.vodPosition,
                        duration: player.vodDuration,
                        onSeek: { seconds in
                            player.seek(by: seconds)
                            scheduleHide()
                        },
                        onPress: {
                            player.togglePlayPause()
                            scheduleHide()
                        },
                        onFocusChange: { focused in
                            holdsFocus("scrubber", focused)
                        }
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
                        onFocusMove: scheduleHide,
                        onHoldsFocus: { holdsFocus("list", $0) },
                        carriesFocus: $listCarriesFocus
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
        HStack(spacing: Theme.Spacing.md) {
            if isPlaylist {
                iconControl("gobackward.10", label: "Înapoi 10s") {
                    player.seek(by: -10)
                }
                .onMoveCommand(perform: goBackButton)
            } else {
                iconControl("backward.fill", label: "Postul anterior") {
                    onPrevStation()
                }
                .onMoveCommand(perform: goBackButton)
            }

            playControl

            if isPlaylist {
                iconControl("goforward.10", label: "Înainte 10s") {
                    player.seek(by: 10)
                }
            } else {
                iconControl("forward.fill", label: "Postul următor") {
                    onNextStation()
                }
            }

            iconControl(
                isFavorite ? "heart.fill" : "heart",
                label: isFavorite ? "Elimină din favorite" : "Adaugă la favorite",
                tint: isFavorite ? Theme.primary : Theme.textPrimary
            ) { onToggleFavorite() }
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
        Button(action: onBack) {
            PlayerBackLabel(title: "Înapoi", isFocused: focus == .back)
        }
        .buttonStyle(OwnFocusButtonStyle())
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
            Text("LIVE")
        }
        .font(.system(size: 18, weight: .heavy))
        .foregroundStyle(.white)
        .padding(.horizontal, 14)
        .padding(.vertical, 8)
        .background(Theme.primary, in: Capsule())
    }

    private var countPill: some View {
        Text("\(player.playlistIndex + 1) / \(player.playlistCount)")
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

    private func catcherMove(_ direction: MoveCommandDirection) {
        switch direction {
        case .left where isVOD: jump(by: -VodScrubber.step)
        case .right where isVOD: jump(by: VodScrubber.step)
        default: reveal()
        }
    }

    /// Seeks with the controls hidden; quick presses add up in the badge.
    private func jump(by seconds: Double) {
        player.seek(by: seconds)
        seekJump = (seekJump ?? 0) + seconds
        seekJumpTask?.cancel()
        seekJumpTask = Task { @MainActor in
            try? await Task.sleep(nanoseconds: 1_800_000_000)
            guard !Task.isCancelled else { return }
            seekJump = nil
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
        Task { @MainActor in
            try? await Task.sleep(nanoseconds: 40_000_000)
            focus = .play
        }
    }

    private func holdsFocus(_ part: String, _ focused: Bool) {
        if focused {
            focusHolders.insert(part)
        } else {
            focusHolders.remove(part)
        }
        scheduleHide()
    }

    private func scheduleHide() {
        hideTask?.cancel()
        hideTask = Task { @MainActor in
            try? await Task.sleep(nanoseconds: 4_000_000_000)
            guard !Task.isCancelled else { return }
            // A long-press menu holds the focus: wait until it closes.
            guard !focusHolders.isEmpty || focus != nil else {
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

/// The player's back button: a dark capsule, in focus white and lifted,
/// as the round buttons.
private struct PlayerBackLabel: View {
    let title: String
    let isFocused: Bool

    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: "chevron.left")
                .font(.system(size: 26, weight: .heavy))
            Text(title)
                .font(.system(size: 26, weight: .semibold))
        }
        .foregroundStyle(isFocused ? .black : .white)
        .padding(.horizontal, 32)
        .padding(.vertical, 20)
        .background(
            Capsule().fill(isFocused ? Color.white : Color.black.opacity(0.55))
        )
        .scaleEffect(isFocused ? 1.1 : 1.0)
        .shadow(
            color: .black.opacity(isFocused ? 0.5 : 0.3),
            radius: isFocused ? 20 : 10, x: 0, y: 8
        )
        .animation(.spring(response: 0.28, dampingFraction: 0.72),
                   value: isFocused)
    }
}
