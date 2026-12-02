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

    @Environment(\.scenePhase) private var scenePhase

    @State private var isNowPlayingPresented = false
    @State private var isSettingsPresented = false

    /// The card Now Playing was opened from, to give focus back to it.
    /// Nil when one of the hero's buttons opened it: tvOS gives focus
    /// back to the button by itself.
    @State private var openedCard: OpenedCard?
    @State private var focusRequest: CardFocusRequest?

    /// Set when the scene goes to the background, so a return to the
    /// foreground is told apart from closing Control Center (`.inactive`).
    @State private var wasInBackground = false

    var body: some View {
        ZStack {
            Theme.background.ignoresSafeArea()
            content
        }
        .preferredColorScheme(.dark)
        .fullScreenCover(
            isPresented: $isNowPlayingPresented,
            onDismiss: nowPlayingClosed
        ) {
            NowPlayingScreen(
                appState: appState,
                player: playback.player,
                playback: playback,
                songRatings: songRatings,
                onBack: { isNowPlayingPresented = false }
            )
        }
        .fullScreenCover(isPresented: $isSettingsPresented) {
            SettingsScreen(
                seekMode: $appState.seekMode,
                playback: playback,
                onBack: { isSettingsPresented = false }
            )
        }
        .task {
            playback.start(appState: appState)
            await appState.loadStations()
        }
        .onChange(of: scenePhase) { _, phase in
            handleScenePhase(phase)
        }
    }

    @ViewBuilder
    private var content: some View {
        if appState.stations.isEmpty && appState.isLoading {
            LoadingState()
        } else if let error = appState.loadError, appState.stations.isEmpty {
            ErrorState(message: error) {
                Task { await appState.loadStations() }
            }
        } else {
            HomeView(
                appState: appState,
                focusRequest: focusRequest,
                onCommand: handle,
                onOpenSettings: { isSettingsPresented = true }
            )
            // Siri Remote Play/Pause anywhere on the home screen toggles
            // the current station. Now Playing is modal, so it never
            // fires together with the handler there.
            .onPlayPauseCommand { playback.togglePlayback() }
        }
    }

    // MARK: - Navigation

    private func handle(_ command: HomeCommand) {
        switch command {
        case let .press(station, shelf):
            pressed(station, in: shelf)
        case let .playPause(station):
            // The hero shows the station that plays, or after a launch
            // the one that will: its button starts that one.
            let wasCurrent = tuneIn(station)
            if station.kind != .radio {
                present(from: nil, station)
            } else if wasCurrent {
                playback.togglePlayback()
            }
        case let .skip(station, step):
            let next = step > 0
                ? appState.nextStation(after: station)
                : appState.previousStation(before: station)
            guard let next else { return }
            tuneIn(next)
            if next.kind != .radio {
                present(from: nil, next)
            }
        case let .openPlayer(station):
            tuneIn(station)
            present(from: nil, station)
        }
    }

    /// A press on the card of `station`, in `shelf`: the row as it is
    /// shown, whose order previous / next walk from then on.
    private func pressed(_ station: Station, in shelf: StationShelf) {
        let wasCurrent = tuneIn(station, order: shelf.stations.map(\.id))
        switch StationPress.action(
            kind: station.kind,
            isCurrent: wasCurrent,
            wantsToPlay: playback.wantsToPlay
        ) {
        case .tuneIn: break
        case .resume: playback.resume()
        // Also a TV or a playlist station at once: its picture and its
        // controls are on Now Playing.
        case .openPlayer: present(from: shelf, station)
        }
    }

    /// Makes `station` the current one, which starts it. Returns whether
    /// it already was.
    ///
    /// Tuning in counts a play: once per station, not again for the
    /// press that opens Now Playing on it or pauses it.
    ///
    /// - Parameter order: the row the station's card was pressed in,
    ///   which previous / next walk from then on. Nil for the hero's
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

    /// Now Playing closed: the card it was opened from takes focus back.
    private func nowPlayingClosed() {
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

    private func handleScenePhase(_ phase: ScenePhase) {
        switch phase {
        case .background:
            wasInBackground = true
        case .active where wasInBackground:
            wasInBackground = false
            Task { await appState.onAppResumed() }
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
    let playback: PlaybackCoordinator
    let onBack: () -> Void

    var body: some View {
        ZStack {
            Theme.background.ignoresSafeArea()
            SettingsView(seekMode: $seekMode, playback: playback)
        }
        .preferredColorScheme(.dark)
        .tint(Theme.primary)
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
                    onBack: onBack,
                    onToggleFavorite: { appState.toggleFavorite(station) },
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
        .preferredColorScheme(.dark)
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
                Text("Reîncearcă")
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
                .frame(width: 48, height: 48)
            Text("Radio Crestin")
                .font(.system(size: 22, weight: .bold))
                .foregroundStyle(Theme.textPrimary)
        }
    }
}
