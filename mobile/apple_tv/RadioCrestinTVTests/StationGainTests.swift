import XCTest
@testable import RadioCrestinTV

/// The station's loudness gain: the dB to linear math, and on which streams
/// the app applies it rather than the backend's HLS pipeline.
final class StationGainTests: XCTestCase {
    private let origin: Set<String> = HlsStartVariant.hosts

    private let originHls = StationStream(
        order: 0, type: "HLS",
        streamUrl: "https://hls.radiocrestin.ro/hls/rve-cluj/index.m3u8"
    )
    private let direct = StationStream(
        order: 1, type: "direct_stream",
        streamUrl: "https://cj.rve.ro/rvecj.mp3"
    )

    private func toApply(
        _ gain: Double?,
        _ stream: StationStream,
        kind: StationKind = .radio
    ) -> Double {
        StationGain.decibelsToApply(
            stationGainDb: gain, kind: kind, stream: stream,
            originHosts: origin
        )
    }

    // MARK: - Where it applies

    func test_a_direct_stream_gets_the_station_gain() {
        XCTAssertEqual(toApply(-8.5, direct), -8.5)
        XCTAssertEqual(toApply(2, direct), 2)
    }

    func test_the_origin_hls_already_carries_it() {
        XCTAssertEqual(toApply(-8.5, originHls), 0)
        let live = StationStream(
            order: 0, type: "HLS",
            streamUrl: "https://LIVE.radiocrestin.ro/hls/x/index.m3u8"
        )
        XCTAssertEqual(toApply(-8.5, live), 0)
    }

    func test_hls_of_another_host_does_not_carry_it() {
        let elsewhere = StationStream(
            order: 0, type: "HLS",
            streamUrl: "https://cdn.example.com/live/index.m3u8"
        )
        XCTAssertEqual(toApply(-3, elsewhere), -3)
    }

    func test_a_direct_stream_on_an_origin_host_is_not_hls_and_gets_it() {
        let mp3 = StationStream(
            order: 0, type: "direct_stream",
            streamUrl: "https://hls.radiocrestin.ro/radio.mp3"
        )
        XCTAssertEqual(toApply(-4, mp3), -4)
    }

    func test_only_live_radio_gets_it() {
        XCTAssertEqual(toApply(-6, direct, kind: .tv), 0)
        XCTAssertEqual(toApply(-6, direct, kind: .playlist), 0)
    }

    func test_no_gain_or_a_broken_one_is_none() {
        XCTAssertEqual(toApply(nil, direct), 0)
        XCTAssertEqual(toApply(.nan, direct), 0)
        XCTAssertEqual(toApply(.infinity, direct), 0)
    }

    // MARK: - dB to linear

    func test_linear_factor() {
        XCTAssertEqual(StationGain.linear(decibels: 0), 1, accuracy: 1e-12)
        XCTAssertEqual(StationGain.linear(decibels: -20), 0.1, accuracy: 1e-12)
        XCTAssertEqual(StationGain.linear(decibels: 20), 10, accuracy: 1e-9)
        XCTAssertEqual(
            StationGain.linear(decibels: -6), 0.501187, accuracy: 1e-6
        )
    }

    func test_player_volume_attenuates() {
        XCTAssertEqual(
            StationGain.playerVolume(decibels: -8.5), 0.375837, accuracy: 1e-5
        )
        XCTAssertEqual(StationGain.playerVolume(decibels: -20), 0.1, accuracy: 1e-6)
    }

    func test_player_volume_caps_a_boost_at_0_dB() {
        XCTAssertEqual(StationGain.playerVolume(decibels: 0), 1)
        XCTAssertEqual(StationGain.playerVolume(decibels: 6.5), 1)
        XCTAssertEqual(StationGain.playerVolume(decibels: .nan), 1)
    }

    // MARK: - Wire

    func test_station_decodes_its_gain_and_older_payloads_lack_it() throws {
        let withGain = Data("""
        {"id": 1, "slug": "r", "title": "R", "order": 0,
         "station_streams": [], "audio_gain_db": -4.5}
        """.utf8)
        let without = Data("""
        {"id": 1, "slug": "r", "title": "R", "order": 0,
         "station_streams": []}
        """.utf8)
        let decoder = JSONDecoder()
        XCTAssertEqual(
            try decoder.decode(Station.self, from: withGain).audioGainDb, -4.5
        )
        XCTAssertNil(try decoder.decode(Station.self, from: without).audioGainDb)
    }

    func test_the_saved_catalog_keeps_the_gain() throws {
        let station = try JSONDecoder().decode(Station.self, from: Data("""
        {"id": 1, "slug": "r", "title": "R", "order": 0,
         "station_streams": [], "audio_gain_db": 2}
        """.utf8))
        let copy = try JSONDecoder().decode(
            Station.self, from: JSONEncoder().encode(station)
        )
        XCTAssertEqual(copy.audioGainDb, 2)
    }
}

/// The engine applies the gain to what it loads: the synchronous tests end
/// before the run loop turns, so AVPlayer never loads anything.
@MainActor
final class AudioPlayerGainTests: XCTestCase {
    /// Port 9 (discard) on the loopback: nothing answers there.
    private let direct = StationStream(
        order: 0, type: "direct_stream",
        streamUrl: "http://127.0.0.1:9/radio.mp3"
    )
    private let hls = StationStream(
        order: 0, type: "HLS",
        streamUrl: "http://127.0.0.1:9/hls/test/index.m3u8"
    )

    /// An engine whose HLS origin is the loopback, so `hls` is the
    /// backend's (it carries the gain), loaded without the hold proxy.
    private func makePlayer() -> AudioPlayer {
        AudioPlayer(
            reportError: { _, _, _ in },
            originHosts: ["127.0.0.1"],
            isHoldProxyEnabled: { false }
        )
    }

    private func station(
        _ streams: [StationStream],
        gain: Double?,
        type: String? = nil,
        items: [PlaylistItem]? = nil
    ) -> Station {
        Station(
            id: 1, slug: "test", title: "Test", order: 0,
            thumbnailUrl: nil, totalListeners: nil,
            stationStreams: streams, uptime: nil, nowPlaying: nil,
            reviewsStats: nil, stationType: type, playlistItems: items,
            hlsDvrStreamUrl: nil, audioGainDb: gain
        )
    }

    func test_a_direct_stream_plays_attenuated_by_the_station_gain() {
        let player = makePlayer()

        player.play(station([direct], gain: -6))

        XCTAssertEqual(player.appliedGainDecibels, -6)
        XCTAssertEqual(player.avPlayer.volume, 0.501187, accuracy: 1e-5)
    }

    func test_the_origin_hls_plays_at_full_volume() {
        let player = makePlayer()

        player.play(station([hls, direct], gain: -6))

        XCTAssertEqual(player.appliedGainDecibels, 0)
        XCTAssertEqual(player.avPlayer.volume, 1)
    }

    func test_a_boost_on_a_direct_stream_is_capped_at_0_dB() {
        let player = makePlayer()

        player.play(station([direct], gain: 6.5))

        XCTAssertEqual(player.appliedGainDecibels, 6.5)
        XCTAssertEqual(player.avPlayer.volume, 1)
    }

    func test_a_new_gain_from_the_catalog_is_heard_at_once() {
        let player = makePlayer()
        player.play(station([direct], gain: -6))

        player.stationDidUpdate(station([direct], gain: -20))

        XCTAssertEqual(player.avPlayer.volume, 0.1, accuracy: 1e-5)
    }

    func test_a_playlist_after_a_quiet_station_plays_at_full_volume() {
        let player = makePlayer()
        player.play(station([direct], gain: -6))
        let item = PlaylistItem(
            id: 1, order: 0, type: "audio",
            url: "http://127.0.0.1:9/item.mp3", title: "Item",
            thumbnailUrl: nil, durationSeconds: nil
        )

        player.play(
            station([], gain: -6, type: "playlist", items: [item])
        )

        XCTAssertEqual(player.appliedGainDecibels, 0)
        XCTAssertEqual(player.avPlayer.volume, 1)
    }
}
