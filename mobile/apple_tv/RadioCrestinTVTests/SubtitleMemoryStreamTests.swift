import AVFoundation
import UIKit
import XCTest
@testable import RadioCrestinTV

/// The subtitles' language chosen on one video shows on the next ones by
/// itself, as the app plays them: another TV channel, a playlist's videos,
/// the next launch; "Dezactivate" stays off. Plays Apple's sample HLS,
/// with English, French, Spanish and Japanese WebVTT subtitles, from the
/// internet, so it runs only when asked:
///
///     TEST_RUNNER_RC_NETWORK_TESTS=1 xcodebuild test … \
///       -only-testing:RadioCrestinTVTests/SubtitleMemoryStreamTests
///
/// The videos show full screen in the test host while they play: a
/// screenshot taken at "SUBTITLES: second video" shows the second one's
/// French lines.
@MainActor
final class SubtitleMemoryStreamTests: XCTestCase {
    private static let sample =
        "https://devstreaming-cdn.apple.com/videos/streaming/examples/bipbop_16x9/bipbop_16x9_variant.m3u8"

    private var settings: UserDefaults!
    private var screen: UIView?

    override func setUp() async throws {
        try XCTSkipUnless(
            ProcessInfo.processInfo.environment["RC_NETWORK_TESTS"] == "1",
            "plays Apple's sample from the internet: RC_NETWORK_TESTS=1"
        )
        let suite = "SubtitleMemoryStreamTests.\(UUID().uuidString)"
        settings = try XCTUnwrap(UserDefaults(suiteName: suite))
        addTeardownBlock { UserDefaults().removePersistentDomain(forName: suite) }
    }

    override func tearDown() async throws {
        screen?.removeFromSuperview()
    }

    func test_the_language_chosen_shows_on_every_later_video() async throws {
        let player = makePlayer()
        player.play(tv(id: 1))
        _ = try await shownLanguage(by: player)
        let french = try XCTUnwrap(player.subtitles.options.first { $0.language == "fr" })

        player.subtitles.choose(french)

        let first = try await shownLanguage(by: player)
        XCTAssertEqual(first, "fr", "the first video")
        player.play(tv(id: 2))
        let second = try await shownLanguage(by: player)
        XCTAssertEqual(second, "fr", "another TV channel")
        print("SUBTITLES: second video shows \(second ?? "none")")
        try await Task.sleep(for: .seconds(6)) // for the screenshot
        player.play(playlist(id: 3))
        let playlistVideo = try await shownLanguage(by: player)
        XCTAssertEqual(playlistVideo, "fr", "a playlist's video")
        player.nextItem()
        let nextVideo = try await shownLanguage(by: player)
        XCTAssertEqual(nextVideo, "fr", "the playlist's next video")
        player.stop()

        let relaunched = makePlayer()
        relaunched.play(tv(id: 1))
        let afterRelaunch = try await shownLanguage(by: relaunched)
        XCTAssertEqual(afterRelaunch, "fr", "the next launch")
        relaunched.stop()
    }

    func test_off_stays_off_on_later_videos() async throws {
        let player = makePlayer()
        player.play(tv(id: 1))
        _ = try await shownLanguage(by: player)
        player.subtitles.choose(player.subtitles.options.first { $0.language == "fr" })

        player.subtitles.choose(nil)

        let first = try await shownLanguage(by: player)
        XCTAssertNil(first, "off on the first video")
        player.play(tv(id: 2))
        let second = try await shownLanguage(by: player)
        XCTAssertNil(second, "off on another TV channel")
        player.play(playlist(id: 3))
        let playlistVideo = try await shownLanguage(by: player)
        XCTAssertNil(playlistVideo, "off on a playlist's video")
        player.stop()
    }

    // MARK: - Helpers

    private func makePlayer() -> AudioPlayer {
        let player = AudioPlayer(reportError: { _, _, _ in }, settings: settings)
        show(player.avPlayer)
        return player
    }

    /// The language of the subtitles that show once the video played a
    /// while (nil for none), checked against what the app says shows.
    private func shownLanguage(by player: AudioPlayer) async throws -> String? {
        let deadline = Date().addingTimeInterval(30)
        while player.avPlayer.currentItem?.status != .readyToPlay
                || player.subtitles.options.isEmpty {
            guard Date() < deadline else {
                throw XCTSkip("Apple's sample stream did not play")
            }
            try await Task.sleep(for: .milliseconds(100))
        }
        try await Task.sleep(for: .seconds(3))
        let item = try XCTUnwrap(player.avPlayer.currentItem)
        let legible = try await item.asset.loadMediaSelectionGroup(for: .legible)
        let shown = item.currentMediaSelection.selectedMediaOption(in: try XCTUnwrap(legible))
        XCTAssertEqual(
            player.subtitles.selected?.language, shown?.extendedLanguageTag,
            "the app says what shows"
        )
        return shown?.extendedLanguageTag
    }

    /// The video full screen in the test host, for a screenshot.
    private func show(_ player: AVPlayer) {
        let window = UIApplication.shared.connectedScenes
            .compactMap { ($0 as? UIWindowScene)?.keyWindow }
            .first
        guard let window else { return }
        screen?.removeFromSuperview()
        let view = VideoSurfaceView.PlayerLayerView(frame: window.bounds)
        view.playerLayer.player = player
        view.playerLayer.videoGravity = .resizeAspect
        view.backgroundColor = .black
        window.addSubview(view)
        screen = view
    }

    private func tv(id: Int) -> Station {
        station(id: id, type: "tv", streams: [
            StationStream(order: 0, type: "HLS", streamUrl: Self.sample),
        ])
    }

    private func playlist(id: Int) -> Station {
        station(id: id, type: "playlist", items: (0..<2).map {
            PlaylistItem(
                id: id * 10 + $0, order: $0, type: "video",
                url: Self.sample, title: "Video \($0 + 1)",
                thumbnailUrl: nil, durationSeconds: nil
            )
        })
    }

    private func station(
        id: Int, type: String,
        streams: [StationStream] = [], items: [PlaylistItem]? = nil
    ) -> Station {
        Station(
            id: 990_000 + id,
            slug: "subtitles-test-\(id)",
            title: "Subtitles \(id)",
            order: 0,
            thumbnailUrl: nil,
            totalListeners: nil,
            stationStreams: streams,
            uptime: nil,
            nowPlaying: nil,
            reviewsStats: nil,
            stationType: type,
            playlistItems: items,
            hlsDvrStreamUrl: nil
        )
    }
}
