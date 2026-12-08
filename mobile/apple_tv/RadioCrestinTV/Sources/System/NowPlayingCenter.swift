import Combine
import MediaPlayer
import UIKit

/// A command the system sends to the Now Playing app — from the Siri
/// Remote while the app is in the background, Control Center, Siri or
/// another device controlling the Apple TV.
enum RemoteCommand {
    case togglePlayPause
    case play
    case pause
    /// The next item of a playlist (the next station after its last), or
    /// the next station.
    case next
    case previous
    /// Skips an on-demand item by these seconds (negative: back); on a
    /// live station, the station after (before).
    case skip(TimeInterval)
    /// Moves an on-demand item to this position (the system's scrubber).
    case seek(to: TimeInterval)
    case rate(SongRating)
}

/// Acts on remote commands. Implemented by `PlaybackCoordinator`, which
/// owns the policy (see its `handle(_:)`).
@MainActor
protocol RemoteCommandHandling: AnyObject {
    func handle(_ command: RemoteCommand) -> MPRemoteCommandHandlerStatus
}

/// What the system's Now Playing shows for the playing station.
struct NowPlayingSnapshot: Equatable {
    let title: String
    let artist: String?
    let album: String?
    /// Song art first, then the station logo: the first that loads shows.
    /// Asked of the CDN at `artworkPixels`.
    let artworkURLs: [URL]
    let isLiveStream: Bool
    /// A playlist's item: its length, 0 until known. The system then
    /// shows its progress and offers skipping and scrubbing.
    let duration: TimeInterval
    /// The song can be liked or disliked: a radio song with a title.
    let canRate: Bool
    /// The listener wants audio: playing, or connecting to a station (a
    /// stall or a pending retry included). The system then offers Pause,
    /// which cancels the connection, as the on-screen button does; with
    /// rate 0 it would offer Play, which has nothing to start.
    let isPlaying: Bool
    /// Pictures (TV, a playlist's video) rather than sound: the system
    /// says so, and the remote then offers what fits.
    let isVideo: Bool

    /// The artwork's width in pixels: the system keeps it as a 768 × 768
    /// picture (mediaremoted logs the size), to which it enlarged the
    /// API's 250 px thumbnails.
    static let artworkPixels: CGFloat = 768

    /// Nil when there is nothing to show: no station, or playback stopped.
    ///
    /// A radio song shows as title / artist with the station as album.
    /// Without a song (TV, playlists, a station with no metadata) the
    /// station name is the title and nothing repeats it below.
    init?(
        station: Station?,
        state: AudioPlayer.PlaybackState,
        item: PlaylistItem? = nil,
        duration: TimeInterval = 0
    ) {
        guard let station else { return nil }
        switch state {
        case .idle:
            return nil
        case .connecting, .playing:
            isPlaying = true
        case .paused, .failed:
            isPlaying = false
        }
        let song = station.kind == .radio ? station.songTitle : ""
        if station.kind == .playlist, let item {
            // The item, from its playlist.
            title = item.title
            artist = nil
            album = station.title
        } else if song.isEmpty {
            // As in the app: the station's name as the song, and the
            // station's line under it.
            title = station.title
            artist = nil
            album = station.title
        } else {
            title = song
            artist = station.songArtist.isEmpty ? nil : station.songArtist
            album = station.title
        }
        artworkURLs = station.displayThumbnailURLs.map {
            ArtworkURL.sized($0, pixels: Self.artworkPixels)
        }
        // Radio and TV are live broadcasts; playlist items are on demand.
        isLiveStream = station.kind != .playlist
        self.duration = station.kind == .playlist ? duration : 0
        canRate = !song.isEmpty
        isVideo = station.kind == .tv || item?.isVideo == true
    }

    var isOnDemand: Bool { !isLiveStream }
}

/// Shows the playing station in the system's Now Playing and answers the
/// remote commands sent to it.
///
/// The audio keeps playing in the background (`AVAudioSession`
/// `.playback`), but without this tvOS did not know what was playing:
/// Control Center showed nothing and the Siri Remote could not pause the
/// app from the Home screen.
///
/// A playlist's on-demand item shows its progress and takes skips of 10 s
/// and the scrubber; next and previous move among its items. On a live
/// station the skips change the station, as fast-forward and rewind do
/// on Android TV. A radio song takes the like and the dislike. Rate,
/// repeat and shuffle stay off.
@MainActor
final class NowPlayingCenter {
    private weak var handler: RemoteCommandHandling?
    private weak var player: AudioPlayer?
    private var subscription: AnyCancellable?
    private var positionWatch: AnyCancellable?
    /// The video's subtitles, offered beside it (`subtitlesChanged`).
    private var subtitlesWatch: AnyCancellable?
    /// The likes and dislikes, for the system's feedback commands.
    private var songRatings: SongRatings?

    /// Where the system thinks an on-demand item is: what was last
    /// published, from which it counts on by itself at the playback rate.
    private var publishedPosition: (seconds: TimeInterval, at: Date)?

    /// The snapshot on screen; artwork that finishes loading is attached
    /// only if it still belongs to it.
    private var shown: NowPlayingSnapshot?

    /// The artwork candidates last asked for. A snapshot that changes
    /// only its title or playback rate keeps them, and is not reloaded
    /// (nor retried after a failure).
    private var artworkRequest: [URL] = []
    private var artworkTask: Task<Void, Never>?

    /// The artwork for `artworkRequest`, loaded through `ArtworkLoader`.
    /// Kept here while the request stands: the loader's memory may let
    /// the picture go, and the info for a pause would then lose it.
    private var artwork: MPMediaItemArtwork?

    private var onDemandCommands: [MPRemoteCommand] {
        [MPRemoteCommandCenter.shared().changePlaybackPositionCommand]
    }

    private var playbackCommands: [MPRemoteCommand] {
        let center = MPRemoteCommandCenter.shared()
        return [
            center.togglePlayPauseCommand,
            center.playCommand,
            center.pauseCommand,
            center.stopCommand,
            center.nextTrackCommand,
            center.previousTrackCommand,
            center.skipForwardCommand,
            center.skipBackwardCommand,
        ]
    }

    /// Registers the commands and follows the playing station and the
    /// player's state. Later calls do nothing.
    func start(
        appState: AppState,
        player: AudioPlayer,
        songRatings: SongRatings,
        handler: RemoteCommandHandling
    ) {
        guard subscription == nil else { return }
        self.handler = handler
        self.player = player
        self.songRatings = songRatings
        registerCommands()
        subscription = Publishers.CombineLatest4(
            appState.$currentStation,
            player.$state,
            player.$currentPlaylistItem,
            player.$vodDuration.removeDuplicates()
        )
        .map { NowPlayingSnapshot(station: $0, state: $1, item: $2, duration: $3) }
        .removeDuplicates()
        .sink { [weak self] snapshot in self?.showAfterFrame(snapshot) }
        // A seek, from the screen or the system, moves the position away
        // from where the system counts it: it is told again.
        positionWatch = player.$vodPosition
            .sink { [weak self] position in self?.positionMoved(to: position) }
        // Published before they change: read once they have.
        subtitlesWatch = player.subtitles.$options.map { _ in () }
            .merge(with: player.subtitles.$selected.map { _ in () })
            .receive(on: DispatchQueue.main)
            .sink { [weak self] in self?.subtitlesChanged() }
    }

    /// The like and dislike marks follow the song's rating.
    func ratingChanged(for station: Station?) {
        let center = MPRemoteCommandCenter.shared()
        let rating = station.flatMap { songRatings?.rating(of: $0) }
        center.likeCommand.isActive = rating == .liked
        center.dislikeCommand.isActive = rating == .disliked
    }

    // MARK: - Now Playing info

    /// The snapshot waiting for the frame being built, if any.
    private var pendingSnapshot: NowPlayingSnapshot??

    /// Shows `snapshot` once the frame being built is drawn: a change of
    /// station publishes two or three snapshots in the press (the station,
    /// then connecting), and each set the remote commands and the Now
    /// Playing info before the frame that showed the new station. The last
    /// one wins.
    private func showAfterFrame(_ snapshot: NowPlayingSnapshot?) {
        let isScheduled = pendingSnapshot != nil
        pendingSnapshot = .some(snapshot)
        guard !isScheduled else { return }
        RunLoopFrame.afterCommit { [weak self] in
            guard let self, let snapshot = pendingSnapshot else { return }
            pendingSnapshot = nil
            show(snapshot)
        }
    }

    private func show(_ snapshot: NowPlayingSnapshot?) {
        shown = snapshot
        for command in playbackCommands {
            command.isEnabled = snapshot != nil
        }
        for command in onDemandCommands {
            command.isEnabled = snapshot?.isOnDemand == true
        }
        let center = MPRemoteCommandCenter.shared()
        center.likeCommand.isEnabled = snapshot?.canRate == true
        center.dislikeCommand.isEnabled = snapshot?.canRate == true
        loadArtwork(from: snapshot?.artworkURLs ?? [])
        MPNowPlayingInfoCenter.default().nowPlayingInfo =
            snapshot.map(info(for:))
    }

    private func info(for snapshot: NowPlayingSnapshot) -> [String: Any] {
        var info: [String: Any] = [
            MPMediaItemPropertyTitle: snapshot.title,
            MPNowPlayingInfoPropertyIsLiveStream: snapshot.isLiveStream,
            MPNowPlayingInfoPropertyMediaType: (snapshot.isVideo
                ? MPNowPlayingInfoMediaType.video
                : MPNowPlayingInfoMediaType.audio).rawValue,
            MPNowPlayingInfoPropertyPlaybackRate: snapshot.isPlaying ? 1.0 : 0.0,
        ]
        if let artist = snapshot.artist {
            info[MPMediaItemPropertyArtist] = artist
        }
        if let album = snapshot.album {
            info[MPMediaItemPropertyAlbumTitle] = album
        }
        if let artwork {
            info[MPMediaItemPropertyArtwork] = artwork
        }
        if snapshot.isVideo, let subtitles = player?.subtitles,
           let group = subtitles.nowPlayingGroup {
            info[MPNowPlayingInfoPropertyAvailableLanguageOptions] = [group]
            info[MPNowPlayingInfoPropertyCurrentLanguageOptions] = subtitles.nowPlayingSelection
        }
        if snapshot.isOnDemand, let player {
            let position = player.vodPosition
            info[MPNowPlayingInfoPropertyElapsedPlaybackTime] = position
            if snapshot.duration > 0 {
                info[MPMediaItemPropertyPlaybackDuration] = snapshot.duration
            }
            publishedPosition = (position, Date())
        } else {
            publishedPosition = nil
        }
        return info
    }

    /// The video's subtitles came or changed: the system offers them (the
    /// iPhone's remote shows its subtitles button), and the one shown.
    private func subtitlesChanged() {
        let hasSubtitles = player?.subtitles.nowPlayingGroup != nil
        let center = MPRemoteCommandCenter.shared()
        center.enableLanguageOptionCommand.isEnabled = hasSubtitles
        center.disableLanguageOptionCommand.isEnabled = hasSubtitles
        guard let shown else { return }
        MPNowPlayingInfoCenter.default().nowPlayingInfo = info(for: shown)
    }

    /// Tells the system the position again when it is more than 1.5 s
    /// from where the system counts it (a seek, a stall).
    private func positionMoved(to position: TimeInterval) {
        guard let shown, shown.isOnDemand, let published = publishedPosition
        else { return }
        let rate = shown.isPlaying ? 1.0 : 0.0
        let expected = published.seconds
            + Date().timeIntervalSince(published.at) * rate
        guard abs(position - expected) > 1.5 else { return }
        MPNowPlayingInfoCenter.default().nowPlayingInfo = info(for: shown)
    }

    /// Follows the artwork candidates of the snapshot being shown.
    private func loadArtwork(from urls: [URL]) {
        guard urls != artworkRequest else { return }
        artworkRequest = urls
        artworkTask?.cancel()
        artworkTask = nil
        // The song art when it is in memory, otherwise the logo while the
        // song art loads.
        let inMemory = ArtworkLoader.shared.anyCachedImage(for: urls)
        artwork = inMemory.map(Self.artwork(for:))
        guard let preferred = urls.first,
              ArtworkLoader.shared.anyCachedImage(for: [preferred]) == nil
        else { return }
        artworkTask = Task { [weak self] in
            let image = await ArtworkLoader.shared.image(for: urls)
            guard !Task.isCancelled, let image, image !== inMemory,
                  let self
            else { return }
            artwork = Self.artwork(for: image)
            refreshShownInfo(for: urls)
        }
    }

    /// Re-publishes the info with the artwork that just loaded, unless
    /// the station or song moved on meanwhile.
    private func refreshShownInfo(for urls: [URL]) {
        guard let shown, shown.artworkURLs == urls else { return }
        MPNowPlayingInfoCenter.default().nowPlayingInfo = info(for: shown)
    }

    /// Built outside the main actor: MediaPlayer may ask the artwork for
    /// its image on any queue.
    nonisolated private static func artwork(for image: UIImage) -> MPMediaItemArtwork {
        MPMediaItemArtwork(boundsSize: image.size) { _ in image }
    }

    // MARK: - Remote commands

    /// The skip of an on-demand item, as the on-screen buttons skip.
    private static let skipInterval: TimeInterval = 10

    private func registerCommands() {
        let center = MPRemoteCommandCenter.shared()
        let routes: [(MPRemoteCommand, RemoteCommand)] = [
            (center.togglePlayPauseCommand, .togglePlayPause),
            (center.playCommand, .play),
            (center.pauseCommand, .pause),
            // Stopping live radio is pausing it: pause already drops the
            // stream, and play tunes in again at the live edge.
            (center.stopCommand, .pause),
            (center.nextTrackCommand, .next),
            (center.previousTrackCommand, .previous),
            (center.skipForwardCommand, .skip(Self.skipInterval)),
            (center.skipBackwardCommand, .skip(-Self.skipInterval)),
            (center.likeCommand, .rate(.liked)),
            (center.dislikeCommand, .rate(.disliked)),
        ]
        for (command, action) in routes {
            Self.addTarget(to: command) { [weak self] in
                self?.handler?.handle(action) ?? .noActionableNowPlayingItem
            }
            command.isEnabled = false
        }
        center.skipForwardCommand.preferredIntervals = [NSNumber(value: Self.skipInterval)]
        center.skipBackwardCommand.preferredIntervals = [NSNumber(value: Self.skipInterval)]
        center.likeCommand.localizedTitle = "Apreciază"
        center.dislikeCommand.localizedTitle = "Nu îmi place"
        center.changePlaybackPositionCommand.addTarget { [weak self] event in
            guard let event = event as? MPChangePlaybackPositionCommandEvent
            else { return .commandFailed }
            let seconds = event.positionTime
            return MainActor.assumeIsolated {
                self?.handler?.handle(.seek(to: seconds))
                    ?? .noActionableNowPlayingItem
            }
        }
        center.changePlaybackPositionCommand.isEnabled = false
        // The subtitles, from the iPhone's remote: on in a language, or off.
        for (command, enabled) in [
            (center.enableLanguageOptionCommand, true),
            (center.disableLanguageOptionCommand, false),
        ] {
            command.addTarget { [weak self] event in
                guard let event = event as? MPChangeLanguageOptionCommandEvent
                else { return .commandFailed }
                let option = event.languageOption
                return MainActor.assumeIsolated {
                    guard let subtitles = self?.player?.subtitles
                    else { return .noActionableNowPlayingItem }
                    return subtitles.apply(option, enabled: enabled) ? .success : .commandFailed
                }
            }
            command.isEnabled = false
        }
        let unsupported: [MPRemoteCommand] = [
            center.seekForwardCommand,
            center.seekBackwardCommand,
            center.changePlaybackRateCommand,
            center.changeRepeatModeCommand,
            center.changeShuffleModeCommand,
            center.ratingCommand,
            center.bookmarkCommand,
        ]
        for command in unsupported {
            command.isEnabled = false
        }
    }

    /// MediaPlayer calls command handlers on the main thread; should it
    /// ever not, the action still runs on the main actor and the command
    /// is reported handled.
    nonisolated private static func addTarget(
        to command: MPRemoteCommand,
        _ action: @escaping @MainActor () -> MPRemoteCommandHandlerStatus
    ) {
        command.addTarget { _ in
            guard Thread.isMainThread else {
                Task { @MainActor in _ = action() }
                return .success
            }
            return MainActor.assumeIsolated(action)
        }
    }
}
