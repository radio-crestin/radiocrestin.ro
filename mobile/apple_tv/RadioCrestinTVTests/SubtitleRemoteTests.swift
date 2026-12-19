import AVFoundation
import MediaPlayer
import XCTest
@testable import RadioCrestinTV

/// The subtitles of a video reach the system's Now Playing, so the
/// iPhone's Apple TV remote shows them, and its choice is applied. Uses
/// Apple's sample HLS with WebVTT subtitles; skipped offline.
@MainActor
final class SubtitleRemoteTests: XCTestCase {
    private static let sample = URL(string:
        "https://devstreaming-cdn.apple.com/videos/streaming/examples/img_bipbop_adv_example_fmp4/master.m3u8")!

    private func loadedSubtitles() async throws -> (SubtitleSelection, AVPlayerItem) {
        let suite = "SubtitleRemoteTests.\(UUID().uuidString)"
        addTeardownBlock { UserDefaults().removePersistentDomain(forName: suite) }
        let subtitles = SubtitleSelection(defaults: try XCTUnwrap(UserDefaults(suiteName: suite)))
        let item = AVPlayerItem(url: Self.sample)
        subtitles.attach(to: item)
        for _ in 0..<150 where subtitles.options.isEmpty {
            try await Task.sleep(for: .milliseconds(100))
        }
        try XCTSkipIf(subtitles.options.isEmpty, "Apple's sample stream could not be read")
        return (subtitles, item)
    }

    func test_the_remote_is_offered_the_videos_subtitles() async throws {
        let (subtitles, _) = try await loadedSubtitles()

        let group = try XCTUnwrap(subtitles.nowPlayingGroup)
        XCTAssertEqual(group.languageOptions.count, subtitles.options.count)
        XCTAssertTrue(group.languageOptions.allSatisfy { $0.languageOptionType == .legible })
        XCTAssertTrue(subtitles.nowPlayingSelection.isEmpty, "off until chosen")
    }

    func test_the_remotes_choice_turns_them_on_and_off() async throws {
        let (subtitles, item) = try await loadedSubtitles()
        let group = try XCTUnwrap(subtitles.nowPlayingGroup)
        let english = try XCTUnwrap(group.languageOptions.first)

        XCTAssertTrue(subtitles.apply(english, enabled: true))
        XCTAssertNotNil(subtitles.selected)
        XCTAssertEqual(subtitles.nowPlayingSelection.first?.identifier, english.identifier)
        let legible = try await item.asset.loadMediaSelectionGroup(for: .legible)
        XCTAssertNotNil(item.currentMediaSelection.selectedMediaOption(in: try XCTUnwrap(legible)))

        XCTAssertTrue(subtitles.apply(english, enabled: false))
        XCTAssertNil(subtitles.selected)
        XCTAssertTrue(subtitles.nowPlayingSelection.isEmpty)
    }
}
