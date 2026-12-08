import XCTest
@testable import RadioCrestinTV

/// The fireplace: its settings, its crackle that follows the radio, and
/// the videos' list from the API.
@MainActor
final class FireplaceSettingsTests: XCTestCase {
    private func suite() -> UserDefaults {
        UserDefaults(suiteName: UUID().uuidString)!
    }

    func test_a_fresh_install_shows_the_button_with_the_fire_out_and_quiet() {
        let settings = FireplaceSettings(defaults: suite())
        XCTAssertTrue(settings.isAvailable, "the corner button shows by default")
        XCTAssertFalse(settings.isOn, "the fire stays out until it is pressed")
        XCTAssertFalse(settings.burns)
        XCTAssertEqual(settings.soundLevel, .quiet)
    }

    func test_the_corner_button_lights_and_puts_out_the_fire() {
        let settings = FireplaceSettings(defaults: suite())
        settings.toggle()
        XCTAssertTrue(settings.burns)
        settings.toggle()
        XCTAssertFalse(settings.burns)
    }

    func test_hiding_the_button_puts_the_fire_out_and_showing_it_again_does_not_light_it() {
        let settings = FireplaceSettings(defaults: suite())
        settings.toggle()

        settings.setAvailable(false)
        XCTAssertFalse(settings.burns)
        settings.setAvailable(true)
        XCTAssertTrue(settings.burns, "lit as the button left it")

        settings.toggle()
        settings.setAvailable(false)
        settings.setAvailable(true)
        XCTAssertFalse(settings.burns, "out as the button left it")
    }

    func test_choices_are_kept_for_the_next_launch() {
        let defaults = suite()
        let settings = FireplaceSettings(defaults: defaults)
        settings.toggle()
        settings.setAvailable(false)
        settings.soundLevel = .loud

        let next = FireplaceSettings(defaults: defaults)

        XCTAssertFalse(next.isAvailable)
        XCTAssertTrue(next.isOn)
        XCTAssertEqual(next.soundLevel, .loud)
    }

    func test_default_values_show_the_button_again_with_the_fire_out_and_quiet() {
        let defaults = suite()
        let settings = FireplaceSettings(defaults: defaults)
        settings.setAvailable(false)
        settings.toggle()
        settings.soundLevel = .medium

        SettingsDefaults.reset(defaults)
        let next = FireplaceSettings(defaults: defaults)
        settings.resetToDefaults()

        for reset in [next, settings] {
            XCTAssertTrue(reset.isAvailable)
            XCTAssertFalse(reset.isOn)
            XCTAssertEqual(reset.soundLevel, .quiet)
        }
    }

    func test_quiet_is_heard_under_the_radio_and_each_level_louder() {
        XCTAssertEqual(FireplaceSoundLevel.off.share, 0)
        // About 9 dB under the radio; a tenth (-18 dB) was not heard.
        XCTAssertGreaterThanOrEqual(FireplaceSoundLevel.quiet.share, 0.3)
        XCTAssertLessThanOrEqual(FireplaceSoundLevel.quiet.share, 0.4)
        XCTAssertLessThan(FireplaceSoundLevel.quiet.share, FireplaceSoundLevel.medium.share)
        XCTAssertLessThan(FireplaceSoundLevel.medium.share, FireplaceSoundLevel.loud.share)
        XCTAssertLessThan(FireplaceSoundLevel.loud.share, 1)
    }

    /// "make sure the label is like porneste semineul, opreste semineul".
    func test_the_menu_row_says_what_a_press_does() {
        XCTAssertEqual(FireplaceMenuRow.title(isOn: false, files: .ready), "Pornește șemineul")
        XCTAssertEqual(FireplaceMenuRow.title(isOn: true, files: .ready), "Oprește șemineul")
        XCTAssertEqual(FireplaceMenuRow.title(isOn: true, files: .downloading(0.3)), "Oprește șemineul")
        XCTAssertEqual(FireplaceMenuRow.title(isOn: true, files: .failed), "Reîncearcă șemineul")
    }

    /// The fireplace is a row of Settings' menu: after the screensaver the
    /// focus goes back to Settings, whose menu opens again.
    func test_focus_comes_back_to_settings_from_the_fireplace_row() {
        XCTAssertEqual(HomeControl.restored(.fireplace, hasButtons: true, hasScrubber: false,
                                            hasLyrics: false), .settings)
        XCTAssertTrue(HomeControl.fireplace.isInMenu)
        XCTAssertTrue(HomeControl.fireplace.isInCorner)
    }
}

/// A player that only records what it is told.
@MainActor
private final class FakeSoundOutput: FireplaceSoundOutput {
    var volume: Float = 0
    private(set) var isPlaying = false
    private(set) var plays = 0

    func play() {
        isPlaying = true
        plays += 1
    }

    func pause() { isPlaying = false }
}

/// The crackle plays only while the radio is heard.
@MainActor
final class FireplaceMixerTests: XCTestCase {
    private var output: FakeSoundOutput!
    private var mixer: FireplaceMixer!

    override func setUp() async throws {
        output = FakeSoundOutput()
        mixer = FireplaceMixer(output: output, fadeDuration: 0)
        // The fire burns, its sound is here, the radio is heard.
        mixer.update {
            $0.fireBurns = true
            $0.hasSound = true
            $0.radioIsHeard = true
        }
    }

    private func assertSilent(file: StaticString = #filePath, line: UInt = #line) {
        XCTAssertFalse(output.isPlaying, file: file, line: line)
        XCTAssertEqual(output.volume, 0, file: file, line: line)
    }

    func test_plays_quietly_under_the_radio() {
        XCTAssertTrue(output.isPlaying)
        XCTAssertEqual(output.volume, FireplaceSoundLevel.quiet.share)
    }

    func test_follows_the_radio_through_a_pause_and_a_resume() {
        mixer.update { $0.radioIsHeard = false }
        assertSilent()

        mixer.update { $0.radioIsHeard = true }

        XCTAssertTrue(output.isPlaying)
        XCTAssertEqual(output.volume, FireplaceSoundLevel.quiet.share)
    }

    func test_waits_while_the_radio_stalls_to_buffer_or_connects() {
        // A stall: the radio still "plays" but its audio does not move;
        // `Fireplace` then reports it not heard.
        mixer.update { $0.radioIsHeard = false }
        assertSilent()
        mixer.update { $0.radioIsHeard = true }
        XCTAssertTrue(output.isPlaying)
    }

    func test_stays_silent_while_nothing_plays() {
        let quiet = FakeSoundOutput()
        let mixer = FireplaceMixer(output: quiet, fadeDuration: 0)
        mixer.update {
            $0.fireBurns = true
            $0.hasSound = true
        }
        XCTAssertFalse(quiet.isPlaying)
        XCTAssertEqual(quiet.plays, 0)
    }

    func test_goes_out_with_the_fire() {
        mixer.update { $0.fireBurns = false }
        assertSilent()
    }

    func test_the_level_oprit_keeps_only_the_picture() {
        mixer.update { $0.level = .off }
        assertSilent()
    }

    func test_a_new_level_is_heard_at_once_without_a_restart() {
        mixer.update { $0.level = .loud }
        XCTAssertTrue(output.isPlaying)
        XCTAssertEqual(output.plays, 1)
        XCTAssertEqual(output.volume, FireplaceSoundLevel.loud.share)
    }

    func test_stops_when_the_app_leaves_the_screen_and_comes_back_with_it() {
        mixer.update { $0.isAppActive = false }
        assertSilent()

        mixer.update { $0.isAppActive = true }

        XCTAssertTrue(output.isPlaying)
    }

    func test_waits_for_its_sound_to_download() {
        let waiting = FakeSoundOutput()
        let mixer = FireplaceMixer(output: waiting, fadeDuration: 0)
        mixer.update {
            $0.fireBurns = true
            $0.radioIsHeard = true
        }
        XCTAssertFalse(waiting.isPlaying)

        mixer.update { $0.hasSound = true }

        XCTAssertTrue(waiting.isPlaying)
    }

    func test_fades_in_over_half_a_second_and_out_before_pausing() async throws {
        let output = FakeSoundOutput()
        let mixer = FireplaceMixer(output: output, fadeDuration: 0.2)
        mixer.update {
            $0.fireBurns = true
            $0.hasSound = true
            $0.radioIsHeard = true
        }
        XCTAssertTrue(output.isPlaying)
        XCTAssertLessThan(output.volume, FireplaceSoundLevel.quiet.share)
        try await waitUntil { output.volume == FireplaceSoundLevel.quiet.share }

        mixer.update { $0.radioIsHeard = false }
        XCTAssertTrue(output.isPlaying, "still fading out")
        try await waitUntil { !output.isPlaying }
        XCTAssertEqual(output.volume, 0)
    }

    func test_leaving_the_app_mid_fade_stops_at_once() {
        let output = FakeSoundOutput()
        let mixer = FireplaceMixer(output: output, fadeDuration: 0.5)
        mixer.update {
            $0.fireBurns = true
            $0.hasSound = true
            $0.radioIsHeard = true
        }
        mixer.update { $0.isAppActive = false }
        XCTAssertFalse(output.isPlaying)
        XCTAssertEqual(output.volume, 0)
    }

    func test_the_fade_curve_starts_and_ends_where_it_should() {
        XCTAssertEqual(FireplaceMixer.volume(from: 0, to: 0.2, progress: 0), 0)
        XCTAssertEqual(FireplaceMixer.volume(from: 0, to: 0.2, progress: 1), 0.2, accuracy: 0.0001)
        XCTAssertEqual(FireplaceMixer.volume(from: 0.2, to: 0, progress: 1), 0, accuracy: 0.0001)
        // Equal power: past the straight line halfway.
        XCTAssertGreaterThan(FireplaceMixer.volume(from: 0, to: 1, progress: 0.5), 0.5)
    }

    private func waitUntil(
        timeout: TimeInterval = 2,
        _ condition: () -> Bool
    ) async throws {
        let end = Date().addingTimeInterval(timeout)
        while !condition() {
            if Date() > end { return XCTFail("timed out") }
            try await Task.sleep(for: .milliseconds(20))
        }
    }
}

/// The list of videos from `/api/v1/background-videos/`, and the fire's
/// files kept on the Apple TV.
@MainActor
final class BackgroundVideoStoreTests: XCTestCase {
    private static let json = """
    {"videos": [
      {"id": 4, "slug": "rain", "title": "Ploaie", "kind": "rain",
       "video_url": "https://cdn.example.com/rain.mp4", "poster_url": "",
       "sound_url": "", "author": "", "source_url": ""},
      {"id": 1, "slug": "fireplace-hearth", "title": "Șemineu cu lemne",
       "kind": "fireplace", "video_url": "https://cdn.example.com/hearth.mp4",
       "poster_url": "https://cdn.example.com/hearth.jpg",
       "sound_url": "https://cdn.example.com/fire-crackle.m4a",
       "author": "dabatepatvideos",
       "source_url": "https://www.pexels.com/video/wood-burning-in-fireplace-11353677/"},
      {"id": 2, "slug": "fireplace-flames", "title": "Flăcări liniștite",
       "kind": "fireplace", "video_url": "https://cdn.example.com/flames.mp4",
       "poster_url": "", "sound_url": "", "author": "Rafael Visentainer",
       "source_url": ""}
    ]}
    """

    private func videos() throws -> [BackgroundVideoStore.Video] {
        try JSONDecoder().decode(
            BackgroundVideoStore.Envelope.self, from: Data(Self.json.utf8)
        ).videos
    }

    func test_decodes_the_apis_list() throws {
        let list = try videos()
        XCTAssertEqual(list.count, 3)
        let hearth = list[1]
        XCTAssertEqual(hearth.title, "Șemineu cu lemne")
        XCTAssertEqual(hearth.video?.absoluteString, "https://cdn.example.com/hearth.mp4")
        XCTAssertEqual(hearth.sound?.absoluteString, "https://cdn.example.com/fire-crackle.m4a")
        XCTAssertEqual(hearth.poster?.absoluteString, "https://cdn.example.com/hearth.jpg")
        XCTAssertEqual(hearth.sourceName, "Pexels")
    }

    func test_an_empty_sound_or_poster_is_none() throws {
        let flames = try videos()[2]
        XCTAssertNil(flames.sound)
        XCTAssertNil(flames.poster)
        XCTAssertNil(flames.sourceName)
    }

    func test_the_fireplace_is_the_lists_first_fireplace() throws {
        XCTAssertEqual(BackgroundVideoStore.firstFireplace(in: try videos())?.slug, "fireplace-hearth")
        XCTAssertNil(BackgroundVideoStore.firstFireplace(in: [try videos()[0]]))
    }

    // MARK: - The stream and the qualities

    /// The answer with the stream, as the API sends it.
    private static let streamJSON = """
    {"videos": [
      {"id": 3, "slug": "fireplace-embers", "title": "Jar și flăcări mici", "kind": "fireplace",
       "video_url": "https://cdn.example.com/embers/1080p-avc.mp4",
       "hls_url": "https://cdn.example.com/embers/master.m3u8",
       "qualities": [
         {"name": "2160p-hevc", "url": "https://cdn.example.com/embers/2160p-hevc.mp4",
          "width": 3840, "height": 2160, "codecs": "hvc1.2.4.L150.B0", "bitrate": 10061095, "bytes": 81042246},
         {"name": "1080p-hevc", "url": "https://cdn.example.com/embers/1080p-hevc.mp4",
          "width": 1920, "height": 1080, "codecs": "hvc1.2.4.L120.B0", "bitrate": 3525937, "bytes": 28402063},
         {"name": "1080p-avc", "url": "https://cdn.example.com/embers/1080p-avc.mp4",
          "width": 1920, "height": 1080, "codecs": "avc1.640028", "bitrate": 3287443, "bytes": 26480934},
         {"name": "720p-avc", "url": "https://cdn.example.com/embers/720p-avc.mp4",
          "width": 1280, "height": 720, "codecs": "avc1.64001f", "bitrate": 1350066, "bytes": 10875514}
       ],
       "poster_url": "https://cdn.example.com/embers/poster.jpg",
       "sound_url": "https://cdn.example.com/embers/fire-crackle.m4a",
       "author": "IslandHopper X", "source_url": "https://www.pexels.com/video/26583810/",
       "a_field_from_later": {"any": [1, 2]}}
    ]}
    """

    private func embers() throws -> BackgroundVideoStore.Video {
        try JSONDecoder().decode(
            BackgroundVideoStore.Envelope.self, from: Data(Self.streamJSON.utf8)
        ).videos[0]
    }

    private static let tv4K = VideoAbility(outputs4K: true, decodesHEVC: true)
    private static let tv1080 = VideoAbility(outputs4K: false, decodesHEVC: true)
    private static let tvHD = VideoAbility(outputs4K: false, decodesHEVC: false)

    private func kept(_ ability: VideoAbility, of video: BackgroundVideoStore.Video) -> String? {
        video.keptVideo(for: ability)?.lastPathComponent
    }

    func test_decodes_the_stream_and_the_qualities_and_ignores_fields_it_does_not_know() throws {
        let video = try embers()
        XCTAssertEqual(video.stream?.absoluteString, "https://cdn.example.com/embers/master.m3u8")
        XCTAssertEqual(video.qualities?.map(\.name), ["2160p-hevc", "1080p-hevc", "1080p-avc", "720p-avc"])
        XCTAssertEqual(video.qualities?.first?.family, .hevc)
        XCTAssertEqual(video.qualities?.last?.family, .h264)
        XCTAssertEqual(video.video?.lastPathComponent, "1080p-avc.mp4", "the file older apps loop")
    }

    /// The list is saved for the next launch: one saved by an app before
    /// the stream (or an answer from an API before it) still loads.
    func test_a_list_from_before_the_stream_still_decodes_and_keeps_its_video() throws {
        let hearth = try videos()[1]
        XCTAssertNil(hearth.stream)
        XCTAssertNil(hearth.qualities)
        XCTAssertEqual(kept(Self.tv4K, of: hearth), "hearth.mp4")

        let saved = try JSONEncoder().encode([try embers()])
        let loaded = try JSONDecoder().decode([BackgroundVideoStore.Video].self, from: saved)
        XCTAssertEqual(loaded, [try embers()], "saved and loaded again with its stream")
    }

    func test_a_4k_apple_tv_that_decodes_hevc_keeps_the_4k_quality() throws {
        XCTAssertEqual(kept(Self.tv4K, of: try embers()), "2160p-hevc.mp4")
    }

    func test_at_1080p_it_keeps_1080p_hevc_and_without_hevc_1080p_h264() throws {
        XCTAssertEqual(kept(Self.tv1080, of: try embers()), "1080p-hevc.mp4")
        XCTAssertEqual(kept(Self.tvHD, of: try embers()), "1080p-avc.mp4")
        XCTAssertEqual(kept(VideoAbility(outputs4K: true, decodesHEVC: false), of: try embers()),
                       "1080p-avc.mp4", "4K out but no HEVC decoder")
    }

    func test_without_qualities_it_keeps_the_video_url() throws {
        XCTAssertEqual(kept(Self.tv4K, of: try videos()[2]), "flames.mp4")
    }

    func test_a_quality_without_its_name_is_found_by_its_height_and_codec() {
        typealias Quality = BackgroundVideoStore.Quality
        let unnamed = [
            Quality(name: nil, url: "https://cdn.example.com/a.mp4", height: 2160, codecs: "hvc1.2.4.L150.B0"),
            Quality(name: "", url: "https://cdn.example.com/b.mp4", height: 1080, codecs: "avc1.640028"),
        ]
        XCTAssertEqual(Quality.kept(in: unnamed, for: Self.tv4K)?.url, "https://cdn.example.com/a.mp4")
        XCTAssertEqual(Quality.kept(in: unnamed, for: Self.tvHD)?.url, "https://cdn.example.com/b.mp4")

        let only720 = [
            Quality(name: "2160p-hevc", url: "https://cdn.example.com/c.mp4", height: 2160, codecs: nil),
            Quality(name: "720p-avc", url: "https://cdn.example.com/d.mp4", height: 720, codecs: nil),
            Quality(name: "1080p-avc", url: "", height: 1080, codecs: nil),
        ]
        XCTAssertEqual(Quality.kept(in: only720, for: Self.tvHD)?.url, "https://cdn.example.com/d.mp4",
                       "no 1080p H.264 with an address: the first H.264 one")
        XCTAssertNil(Quality.kept(in: [], for: Self.tv4K))
    }
}
