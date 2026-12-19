import Combine
import MediaPlayer
import UIKit

/// Connects the station the listener picked (`AppState.currentStation`)
/// to the audio engine, the metadata sync, and the system's Now Playing
/// and remote commands.
///
/// It lives outside the view tree on purpose: previous / next from the
/// remote or Control Center also arrive while the app is in the
/// background, when SwiftUI may not run view updates such as `onChange`,
/// and the station change must still start playback.
///
/// It owns the audio engine so the root view can hand it to Now Playing
/// without observing it: the engine publishes twice a second during
/// on-demand playback, and a root that observed it re-ran the station
/// rows under the Now Playing cover each time.
///
/// ## Siri Remote Play/Pause
///
/// While the app is frontmost, the press is a `UIPress` that travels the
/// responder chain of the focused view: SwiftUI's `onPlayPauseCommand`
/// on the home screen, on Now Playing, on Settings and on the sheets it
/// opens handles it there. tvOS turns a press into a remote command
/// (`togglePlayPauseCommand`) for the Now Playing app when the app is in
/// the background — and may forward a frontmost press the app left
/// unhandled. To make one press toggle exactly once, a `togglePlayPause`
/// remote command is ignored while the app is active; the explicit play /
/// pause commands (Control Center, Siri, another device) are idempotent
/// and always honoured.
@MainActor
final class PlaybackCoordinator: ObservableObject {
    /// The app's one audio engine.
    let player = AudioPlayer()

    private weak var appState: AppState?
    private var songRatings: SongRatings?
    private let nowPlaying = NowPlayingCenter()
    private var stationChange: AnyCancellable?
    private var stationUpdate: AnyCancellable?
    private var seekModeChange: AnyCancellable?
    private var maintenanceChange: AnyCancellable?
    private var pauseChange: AnyCancellable?
    private var connectingChange: AnyCancellable?
    private var playingChange: AnyCancellable?
    /// When a picked station loads: at once, or once a run of quick
    /// presses stops.
    private var loadSchedule = StationLoadSchedule()

    /// Wires everything once; later calls do nothing.
    func start(appState: AppState, songRatings: SongRatings) {
        guard self.appState == nil else { return }
        self.appState = appState
        self.songRatings = songRatings
        connectMetadataSync(appState: appState, player: player)
        // Restart playback only when the *station* changes, not when its
        // metadata does: every metadata merge re-publishes the station,
        // and re-setting the AVPlayer item each time cut the audio.
        stationChange = appState.$currentStation
            .compactMap { $0 }
            .removeDuplicates { $0.id == $1.id }
            .sink { [weak self] station in self?.tuneIn(to: station) }
        // New stream URLs for the same station reach the engine for its
        // next retry round, a new playlist refresh at once.
        stationUpdate = appState.$currentStation
            .compactMap { $0 }
            .removeDuplicates {
                $0.id == $1.id && $0.stationStreams == $1.stationStreams
                    && $0.playlistRefreshSeconds == $1.playlistRefreshSeconds
            }
            .sink { [weak self] station in
                self?.player.stationDidUpdate(station)
            }
        // The first value only sets the engine's mode: nothing plays yet.
        // A change re-tunes the station, and the song is fetched again for
        // the audio's new position once it plays.
        seekModeChange = appState.$seekMode
            .removeDuplicates()
            .sink { [weak self] mode in self?.player.setSeekMode(mode) }
        // Under maintenance the stations start on their own streams, HLS
        // being down (see `AudioPlayer.skipsHls`).
        maintenanceChange = appState.$maintenance
            .map { $0 != nil }
            .removeDuplicates()
            .sink { [weak self] skips in self?.player.skipsHls = skips }
        // The engine publishes often during on-demand playback; the rows
        // only need to know whether the current station is paused.
        pauseChange = player.$state
            .map { state in
                if case .paused = state { return true }
                return false
            }
            .removeDuplicates()
            .sink { [weak appState] paused in
                appState?.isPlaybackPaused = paused
            }
        // A play counts for "Pentru tine" once it has played 30 s.
        playingChange = player.$state
            .map { state in
                if case .playing = state { return true }
                return false
            }
            .removeDuplicates()
            .sink { [weak appState] playing in
                appState?.audioPlayingChanged(playing)
            }
        connectingChange = player.$state
            .map { state in
                if case .connecting = state { return true }
                return false
            }
            .removeDuplicates()
            .sink { [weak appState] connecting in
                appState?.isPlaybackConnecting = connecting
            }
        // A playlist played to its end hands over to the next station,
        // as a radio would go on; with none after it, it plays again.
        player.onPlaylistFinished = { [weak self] in
            self?.skip(by: 1) ?? false
        }
        player.onPlaylistFetched = { [weak appState] stationId, items in
            appState?.playlistFetched(items, forStationId: stationId)
        }
        nowPlaying.start(
            appState: appState, player: player,
            songRatings: songRatings, handler: self
        )
    }

    /// The Siri Remote Play/Pause press handled in the app (the home
    /// screen, the audio Now Playing screen, Settings and the sheets it
    /// opens): toggles the current station.
    ///
    /// After a relaunch no station is current: the press plays the one
    /// played last, as Apple Music resumes its last item, without opening
    /// Now Playing over the screen the listener is on.
    func togglePlayback() {
        let timeline = StationStartTimeline.shared
        timeline.pressed()
        defer { timeline.handled() }
        guard let appState else { return }
        guard let station = appState.currentStation else {
            if let last = appState.lastPlayedStation {
                appState.selectStation(last)
            }
            return
        }
        if case .idle = player.state {
            player.play(station)
        } else {
            player.togglePlayPause()
        }
    }

    /// Whether the current station plays or is on its way to (see
    /// `AudioPlayer.wantsToPlay`).
    var wantsToPlay: Bool { player.wantsToPlay }

    /// Plays the current station again after a pause, a stop or a
    /// failure: a press on its card on the home screen. Nothing to do
    /// while it plays or connects.
    func resume() {
        StationStartTimeline.shared.pressed()
        guard let station = appState?.currentStation, !player.wantsToPlay
        else { return }
        if case .idle = player.state {
            player.play(station)
        } else {
            player.togglePlayPause()
        }
    }

    /// Moves to the station `step` places away in the row the current
    /// one was opened from. Returns false when there is none.
    @discardableResult
    func skip(by step: Int) -> Bool {
        let timeline = StationStartTimeline.shared
        timeline.pressed()
        defer { timeline.handled() }
        guard let appState, let current = appState.currentStation else {
            return false
        }
        let target = step > 0
            ? appState.nextStation(after: current)
            : appState.previousStation(before: current)
        guard let target else { return false }
        appState.selectStation(target)
        return true
    }

    /// Previous / next as the player's buttons go: through a playlist's
    /// items (`PlaylistStep`), then on to the station before or after.
    /// Returns false when there is nothing that way.
    @discardableResult
    func step(by step: Int) -> Bool {
        let timeline = StationStartTimeline.shared
        timeline.pressed()
        defer { timeline.handled() }
        guard let station = appState?.currentStation else { return false }
        guard station.kind == .playlist else { return skip(by: step) }
        var moved = true
        let toStation = { moved = self.skip(by: step) }
        step > 0
            ? PlaylistStep.next(player, orStation: toStation)
            : PlaylistStep.previous(player, orStation: toStation)
        return moved
    }

    // MARK: - Private

    /// Starts `station`, the one just picked, once the frame that shows it
    /// is drawn: the audio's first steps (AVPlayer's items, the hold
    /// proxy) and what they published made that frame wait. In a run of
    /// quick presses only the station the listener stops on loads (see
    /// `StationLoadSchedule`).
    private func tuneIn(to station: Station) {
        let load = loadSchedule.picked(at: ProcessInfo.processInfo.systemUptime)
        RunLoopFrame.afterCommit { [weak self] in
            // Another pick came within the frame: it starts instead.
            guard let self, appState?.currentStation?.id == station.id
            else { return }
            switch load {
            case .now:
                player.play(station)
            case .afterSettling(let seconds):
                player.play(station, afterSettling: seconds)
            }
        }
    }

    private func connectMetadataSync(appState: AppState, player: AudioPlayer) {
        // Wired before the first fetch so an HLS stream already playing
        // gets the right `?timestamp=` immediately.
        appState.hlsPlaybackTimestampProvider = { [weak player] in
            player?.hlsPlaybackTimestamp
        }
        appState.hlsHeardDateProvider = { [weak player] in
            player?.hlsHeardDate
        }
        appState.followsHlsAudioProvider = { [weak player] in
            player?.followsHlsAudio ?? false
        }
        appState.isPlayingHlsProvider = { [weak player] in
            player?.isPlayingHls ?? false
        }
        appState.isPlayingProvider = { [weak player] in
            player?.isPlaying ?? false
        }
        appState.directStreamPausedAtProvider = { [weak player] in
            player?.directStreamPausedAt
        }
        appState.audioStoppedAtProvider = { [weak player] in
            player?.stoppedAt
        }
        // Additive over the periodic poll, which follows the live song:
        // the song the listener hears is fetched for the audio's position
        // as soon as it is known, when a live item starts playing (a
        // tune-in, a resume, a recovery, the fallback to another stream),
        // and again whenever the audio reaches a song change the HLS
        // playlist announced.
        let refresh: () -> Void = { [weak appState] in
            Task { @MainActor in
                await appState?.refreshMetadataNow()
            }
        }
        player.onLiveAudioStarted = refresh
        player.onAudioReachedSongChange = refresh
    }

    /// Plays the current station unless it is already playing or tuning
    /// in. Live radio resumes at the live edge.
    private func resume(_ station: Station, on player: AudioPlayer) {
        switch player.state {
        case .paused, .failed:
            player.togglePlayPause()
        case .idle:
            player.play(station)
        default:
            break
        }
    }

    private var isFrontmost: Bool {
        UIApplication.shared.applicationState == .active
    }
}

extension PlaybackCoordinator: RemoteCommandHandling {
    func handle(_ command: RemoteCommand) -> MPRemoteCommandHandlerStatus {
        guard let station = appState?.currentStation else {
            return .noActionableNowPlayingItem
        }
        switch command {
        case .togglePlayPause:
            // Frontmost, this is the same press `onPlayPauseCommand`
            // already handled (see the type's documentation).
            guard !isFrontmost else { return .success }
            togglePlayback()
        case .play:
            resume(station, on: player)
        case .pause:
            // Connecting counts: pausing cancels a connection or a pending
            // retry, as the on-screen button does.
            if player.wantsToPlay { player.togglePlayPause() }
        case .next:
            // Among a playlist's items; after its last, the next station.
            return step(by: 1) ? .success : .noSuchContent
        case .previous:
            return step(by: -1) ? .success : .noSuchContent
        case .skip(let seconds):
            // A live station has nothing to skip through: fast-forward
            // and rewind change the station, as on Android TV.
            guard station.kind == .playlist else {
                return skip(by: seconds > 0 ? 1 : -1) ? .success : .noSuchContent
            }
            player.seek(by: seconds)
        case .seek(let position):
            guard station.kind == .playlist else { return .commandFailed }
            player.seek(to: position)
        case .rate(let rating):
            guard let songRatings, !station.songTitle.isEmpty else {
                return .commandFailed
            }
            songRatings.press(rating, for: station)
            nowPlaying.ratingChanged(for: station)
        }
        return .success
    }
}
