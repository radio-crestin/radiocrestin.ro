import AVFoundation
import Combine
import UIKit

/// The fireplace: a fire's video looping, muted, behind the station list,
/// the station page and the resting screen in place of the landscape
/// pictures, and its crackle softly under the radio.
///
/// It follows the radio (`follow`): the fire gives way to a station that
/// is a video. Its crackle plays while it burns, the radio playing or
/// paused (`FireplaceMixer`). Out of the app both stop; the radio goes on
/// alone.
///
/// One for the app (`shared`), as the screens that show it are many and
/// far apart; it lives outside the view tree, as the app's lifecycle
/// reaches it in the background too.
@MainActor
final class Fireplace: ObservableObject {
    static let shared = Fireplace()

    let settings: FireplaceSettings
    let videos: BackgroundVideoStore

    /// The fire's video, muted and looping; nil until its stream or its
    /// file is here.
    @Published private(set) var videoPlayer: AVQueuePlayer?
    /// The fire shows now: lit, its video here, the station not a video.
    @Published private(set) var isShowing = false
    /// Its button stands in the corners: shown in Settings, and the
    /// station not a video, which keeps its own picture (the fire could
    /// not show).
    @Published private(set) var showsButton = false

    private let sound = LoopingSoundOutput()
    private let mixer: FireplaceMixer
    private let videoLoop = VideoLoop()

    private var buttonInSettings = false
    private var burnsInSettings = false
    private var radioIsVideo = false
    private var isAppActive = true

    private var subscriptions: Set<AnyCancellable> = []
    private var radioSubscriptions: Set<AnyCancellable> = []

    init(
        settings: FireplaceSettings? = nil,
        videos: BackgroundVideoStore? = nil
    ) {
        self.settings = settings ?? FireplaceSettings()
        self.videos = videos ?? BackgroundVideoStore()
        mixer = FireplaceMixer(output: sound)
        watchSettings()
        watchFiles()
        watchLifecycle()
    }

    /// Loads the list of videos, then the fire's files once the listener
    /// lit it: nobody else downloads them.
    func refresh() async {
        await videos.refresh()
        if settings.burns { await videos.prepareFiles() }
    }

    /// A download that failed, tried again at once (the corner button).
    func retryDownload() {
        Task { await videos.prepareFiles() }
    }

    /// Follows the radio: a video, which keeps its own picture.
    func follow(_ radio: AudioPlayer) {
        radioSubscriptions = []
        radio.$isVideoContent
            .sink { [weak self] isVideo in
                self?.radioIsVideo = isVideo
                self?.update()
            }
            .store(in: &radioSubscriptions)
    }

    // MARK: - Watching

    private func watchSettings() {
        settings.$isAvailable
            .combineLatest(settings.$isOn)
            .sink { [weak self] available, isOn in
                guard let self else { return }
                let burned = self.burnsInSettings
                // The values sent, not the settings' own: `@Published`
                // sends before it stores.
                self.buttonInSettings = available
                self.burnsInSettings = available && isOn
                self.update()
                // Lit (or lit at launch): its files, downloaded first.
                if self.burnsInSettings && !burned {
                    Task { await self.videos.prepareFiles() }
                } else if !self.burnsInSettings && burned {
                    self.videos.release()
                }
            }
            .store(in: &subscriptions)
        settings.$soundLevel
            .sink { [weak self] level in self?.mixer.update { $0.level = level } }
            .store(in: &subscriptions)
    }

    private func watchFiles() {
        videoLoop.$player
            .sink { [weak self] player in
                self?.videoPlayer = player
                self?.update()
            }
            .store(in: &subscriptions)
        videoLoop.onFailure = { [weak self] video in self?.videos.streamFailed(video) }
        // Its copy here, else its stream.
        videos.$videoFile
            .combineLatest(videos.$videoStream) { file, stream in file ?? stream }
            .removeDuplicates()
            .sink { [weak self] video in self?.loadVideo(video) }
            .store(in: &subscriptions)
        videos.$soundFile
            .removeDuplicates()
            .sink { [weak self] file in
                self?.sound.load(file)
                self?.mixer.update { $0.hasSound = file != nil }
            }
            .store(in: &subscriptions)
    }

    private func watchLifecycle() {
        let center = NotificationCenter.default
        center.publisher(for: UIApplication.didEnterBackgroundNotification)
            .sink { [weak self] _ in self?.setAppActive(false) }
            .store(in: &subscriptions)
        center.publisher(for: UIApplication.willEnterForegroundNotification)
            .sink { [weak self] _ in self?.setAppActive(true) }
            .store(in: &subscriptions)
    }

    private func setAppActive(_ active: Bool) {
        isAppActive = active
        update()
    }

    // MARK: - The fire

    /// On screen, a new video (the copy after the stream) follows the turn
    /// that plays, unseen; off screen it starts at once.
    private func loadVideo(_ video: URL?) {
        videoLoop.play(video, afterTurn: isShowing && isAppActive)
    }

    private func update() {
        let shows = buttonInSettings && !radioIsVideo
        if shows != showsButton { showsButton = shows }
        let burns = burnsInSettings && !radioIsVideo
        let showing = burns && videoPlayer != nil
        if showing != isShowing { isShowing = showing }
        if showing && isAppActive {
            videoPlayer?.play()
        } else {
            videoPlayer?.pause()
        }
        mixer.update {
            $0.fireBurns = burns
            $0.isAppActive = isAppActive
        }
    }
}

/// The fire's video, muted and looping on one player (`AVPlayerLooper`).
///
/// A new video asked for while the fire plays on screen (its copy, after
/// the stream) follows the turn that plays, on the same player and layer:
/// the turn's looper stops adding turns, and a looper of the new video
/// queues its own behind that turn. Both start at their first frame, so
/// the change does not show, and the screen never goes blank between.
@MainActor
final class VideoLoop: ObservableObject {
    /// Nil while there is no video.
    @Published private(set) var player: AVQueuePlayer?
    /// What plays now.
    private(set) var video: URL?
    /// What follows the turn that plays, if anything.
    private(set) var nextVideo: URL?
    /// A video that could not play: a stream, offline.
    var onFailure: (URL) -> Void = { _ in }

    private var looper: AVPlayerLooper?
    /// The next video's looper, queued behind the turn that plays. That
    /// turn's looper is kept until then: letting it go ends the turn at
    /// once.
    private var nextLooper: AVPlayerLooper?
    private var observations: [NSKeyValueObservation] = []
    private var failures: AnyCancellable?
    private var stallCheck: Task<Void, Never>?

    /// Plays `video`: after the turn that plays when `afterTurn` and that
    /// turn moves, else at once; nil stops.
    func play(_ video: URL?, afterTurn: Bool) {
        guard video != (nextVideo ?? self.video) else { return }
        guard let video else { return stop() }
        guard afterTurn, nextVideo == nil, let player,
              player.timeControlStatus == .playing else { return start(video) }
        follow(with: video, on: player)
    }

    private func start(_ video: URL) {
        let player = AVQueuePlayer()
        player.isMuted = true
        // The app decides when the TV may sleep (`SystemScreensaverGuard`):
        // the fire must not keep it awake for good.
        player.preventsDisplaySleepDuringVideoPlayback = false
        player.allowsExternalPlayback = false
        letGo()
        self.video = video
        looper = makeLooper(AVPlayerItem(url: video), on: player, afterTurn: false)
        watch(player)
        self.player = player
    }

    private func stop() {
        letGo()
        player = nil
    }

    private func letGo() {
        stallCheck?.cancel()
        observations = []
        failures = nil
        looper?.disableLooping()
        nextLooper?.disableLooping()
        looper = nil
        nextLooper = nil
        video = nil
        nextVideo = nil
        player?.pause()
    }

    // MARK: - The next video

    /// `video` after the turn that plays. Its duration is loaded first, so
    /// that its looper queues its turns at once.
    private func follow(with video: URL, on player: AVQueuePlayer) {
        nextVideo = video
        let item = AVPlayerItem(url: video)
        Task { [weak self] in
            _ = try? await item.asset.load(.duration)
            guard let self, self.nextVideo == video, self.player === player,
                  self.nextLooper == nil else { return }
            self.queue(item, of: video, on: player)
        }
    }

    private func queue(_ item: AVPlayerItem, of video: URL, on player: AVQueuePlayer) {
        // A turn that does not move (paused, waiting) would never end.
        guard player.timeControlStatus == .playing else { return start(video) }
        looper?.disableLooping()
        nextLooper = makeLooper(item, on: player, afterTurn: true)
    }

    /// A turn began: the next video's first, if one waited.
    private func turnBegan() {
        guard let player, let nextVideo, nextLooper != nil,
              (player.currentItem?.asset as? AVURLAsset)?.url == nextVideo else { return }
        video = nextVideo
        looper = nextLooper
        self.nextVideo = nil
        nextLooper = nil
        stallCheck?.cancel()
    }

    /// A turn that stops moving while the next video waits (a stream that
    /// lost the network after the copy came) gives way to it after a
    /// second. Shorter waits are normal: a looper starting pauses the
    /// player for a moment.
    private func checkStall() {
        guard nextVideo != nil,
              player?.timeControlStatus == .waitingToPlayAtSpecifiedRate else { return }
        stallCheck?.cancel()
        stallCheck = Task { [weak self] in
            try? await Task.sleep(for: .seconds(1))
            guard let self, !Task.isCancelled, let next = self.nextVideo,
                  self.player?.timeControlStatus == .waitingToPlayAtSpecifiedRate else { return }
            self.start(next)
        }
    }

    /// The stream only bridges until the copy is here: at most 1080p, so
    /// that it leaves the copy's download most of the bandwidth (its 4K
    /// variant takes 10 Mbps), as on Android TV. The copy, always a file,
    /// plays whole.
    static let streamMaximumResolution = CGSize(width: 1920, height: 1080)

    /// The looper's turns are copies of its item that do not keep this
    /// cap: each turn of a stream gets it once queued.
    private func capStreamTurns(of player: AVQueuePlayer?) {
        for item in player?.items() ?? [] {
            guard let url = (item.asset as? AVURLAsset)?.url, !url.isFileURL,
                  item.preferredMaximumResolution != Self.streamMaximumResolution else { continue }
            item.preferredMaximumResolution = Self.streamMaximumResolution
        }
    }

    // MARK: - Watching

    private func makeLooper(
        _ item: AVPlayerItem, on player: AVQueuePlayer, afterTurn: Bool
    ) -> AVPlayerLooper {
        let looper = AVPlayerLooper(
            player: player, templateItem: item, timeRange: .invalid,
            existingItemsOrdering: afterTurn
                ? .loopingItemsFollowExistingItems : .loopingItemsPrecedeExistingItems
        )
        // Its turns are queued now if the item's duration is known, else
        // once it loads (its status then changes).
        capStreamTurns(of: player)
        observations.append(looper.observe(\.status, options: [.initial, .new]) { [weak self] looper, _ in
            Task { @MainActor in
                self?.capStreamTurns(of: self?.player)
                self?.statusChanged(of: looper)
            }
        })
        return looper
    }

    private func watch(_ player: AVQueuePlayer) {
        observations += [
            player.observe(\.currentItem) { [weak self] _, _ in
                Task { @MainActor in
                    self?.capStreamTurns(of: self?.player)
                    self?.turnBegan()
                }
            },
            player.observe(\.timeControlStatus) { [weak self] _, _ in
                Task { @MainActor in self?.checkStall() }
            },
        ]
        failures = NotificationCenter.default
            .publisher(for: AVPlayerItem.failedToPlayToEndTimeNotification)
            .compactMap { ($0.object as? AVPlayerItem)?.asset as? AVURLAsset }
            .map(\.url)
            .receive(on: RunLoop.main)
            .sink { [weak self] url in self?.failed(url) }
    }

    /// A looper that cannot loop: its video did not load (a stream,
    /// offline).
    private func statusChanged(of looper: AVPlayerLooper) {
        guard looper.status == .failed else { return }
        if looper === self.looper, let video { failed(video) }
        if looper === nextLooper, let nextVideo { onFailure(nextVideo) }
    }

    /// A video that failed, at its start or midway: the next one, here
    /// already, starts now if one waits.
    private func failed(_ url: URL) {
        guard url == video else { return }
        if let nextVideo { return start(nextVideo) }
        onFailure(url)
    }
}
