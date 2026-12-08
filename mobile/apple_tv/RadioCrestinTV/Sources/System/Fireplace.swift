import AVFoundation
import Combine
import UIKit

/// The fireplace: a fire's video looping, muted, behind the station list,
/// the station page and the resting screen in place of the landscape
/// pictures, and its crackle softly under the radio.
///
/// It follows the radio (`follow`): the crackle plays only while the radio
/// is heard (`FireplaceMixer`), and the fire gives way to a station that
/// is a video. Out of the app both stop; the radio goes on alone.
///
/// One for the app (`shared`), as the screens that show it are many and
/// far apart; it lives outside the view tree, as the app's lifecycle
/// reaches it in the background too.
@MainActor
final class Fireplace: ObservableObject {
    static let shared = Fireplace()

    let settings: FireplaceSettings
    let videos: BackgroundVideoStore

    /// The fire's video, muted and looping; nil until its file is here.
    @Published private(set) var videoPlayer: AVQueuePlayer?
    /// The fire shows now: lit, its video here, the station not a video.
    @Published private(set) var isShowing = false
    /// Its button stands in the corners: shown in Settings, and the
    /// station not a video, which keeps its own picture (the fire could
    /// not show).
    @Published private(set) var showsButton = false

    private let sound = LoopingSoundOutput()
    private let mixer: FireplaceMixer
    private var videoLooper: AVPlayerLooper?
    private var videoFile: URL?

    private var buttonInSettings = false
    private var burnsInSettings = false
    private var radioIsVideo = false
    private var radioPlays = false
    private var radioAudioMoves = false
    private var isAppActive = true

    private var subscriptions: Set<AnyCancellable> = []
    private var radioSubscriptions: Set<AnyCancellable> = []
    private var radioObservations: [NSKeyValueObservation] = []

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

    /// Follows the radio: whether it is heard, its volume, a video.
    func follow(_ radio: AudioPlayer) {
        radioSubscriptions = []
        radio.$state
            .sink { [weak self] state in
                if case .playing = state { self?.radioPlays = true } else { self?.radioPlays = false }
                self?.update()
            }
            .store(in: &radioSubscriptions)
        radio.$isVideoContent
            .sink { [weak self] isVideo in
                self?.radioIsVideo = isVideo
                self?.update()
            }
            .store(in: &radioSubscriptions)
        let avPlayer = radio.avPlayer
        radioObservations = [
            avPlayer.observe(\.timeControlStatus, options: [.initial, .new]) { [weak self] player, _ in
                let moves = player.timeControlStatus == .playing
                Task { @MainActor in
                    self?.radioAudioMoves = moves
                    self?.update()
                }
            },
            avPlayer.observe(\.volume, options: [.initial, .new]) { [weak self] player, _ in
                let volume = player.volume
                Task { @MainActor in
                    self?.mixer.update { $0.radioVolume = volume }
                }
            },
        ]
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
        videos.$videoFile
            .removeDuplicates()
            .sink { [weak self] file in self?.loadVideo(file) }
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

    private func loadVideo(_ file: URL?) {
        guard file != videoFile else { return }
        videoFile = file
        videoLooper?.disableLooping()
        videoLooper = nil
        videoPlayer?.pause()
        guard let file else {
            videoPlayer = nil
            update()
            return
        }
        let player = AVQueuePlayer()
        player.isMuted = true
        // The app decides when the TV may sleep (`SystemScreensaverGuard`):
        // the fire must not keep it awake for good.
        player.preventsDisplaySleepDuringVideoPlayback = false
        player.allowsExternalPlayback = false
        videoLooper = AVPlayerLooper(player: player, templateItem: AVPlayerItem(url: file))
        videoPlayer = player
        update()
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
            $0.radioIsHeard = radioPlays && radioAudioMoves
            $0.isAppActive = isAppActive
        }
    }
}
