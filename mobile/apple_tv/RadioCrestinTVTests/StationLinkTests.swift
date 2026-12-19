import XCTest
@testable import RadioCrestinTV

/// The links the TV's QR codes carry to the phone.
final class StationLinkTests: XCTestCase {

    private func item(id: Int, type: String, url: String) -> PlaylistItem {
        PlaylistItem(
            id: id, order: 1, type: type, url: url, title: "Clip",
            thumbnailUrl: nil, durationSeconds: nil
        )
    }

    func test_a_station_page_has_the_trailing_slash_the_site_serves() {
        XCTAssertEqual(
            StationLink.page(slug: "radio-eldad")?.absoluteString,
            "https://www.radiocrestin.ro/radio-eldad/"
        )
        XCTAssertNil(StationLink.page(slug: ""))
    }

    func test_a_youtube_clip_opens_its_item_and_carries_the_video() {
        let link = StationLink.playlistItem(
            slug: "bcev-live",
            item: item(id: 42, type: "youtube",
                       url: "https://www.youtube.com/watch?v=X3RvK_bJris")
        )
        XCTAssertEqual(
            link?.absoluteString,
            "https://www.radiocrestin.ro/bcev-live/?item=42&yt=X3RvK_bJris"
        )
    }

    func test_a_youtube_playlist_carries_its_list() {
        let link = StationLink.playlistItem(
            slug: "mix",
            item: item(id: 7, type: "youtube_playlist",
                       url: "https://www.youtube.com/playlist?list=PLC77007E23FF423C6")
        )
        XCTAssertEqual(
            link?.absoluteString,
            "https://www.radiocrestin.ro/mix/?item=7&ytlist=PLC77007E23FF423C6"
        )
    }

    func test_a_file_item_carries_only_its_id() {
        let link = StationLink.playlistItem(
            slug: "mix",
            item: item(id: 3, type: "audio", url: "https://example.com/a.mp3")
        )
        XCTAssertEqual(
            link?.absoluteString, "https://www.radiocrestin.ro/mix/?item=3"
        )
    }

    // MARK: - Sharing the song heard

    private func station(
        slug: String = "radio-gosen",
        title: String = "Radio Gosen",
        songId: Int = 2558,
        song: String? = "Chiar dacă munții",
        artist: String? = "Diana Scridon"
    ) -> Station {
        Station(
            id: 1, slug: slug, title: title, order: 0, thumbnailUrl: nil,
            totalListeners: nil, stationStreams: [],
            uptime: nil,
            nowPlaying: song.map {
                NowPlaying(
                    id: 9, timestamp: nil,
                    song: Song(
                        id: songId, name: $0, thumbnailUrl: nil,
                        artist: artist.map { Artist(id: 3, name: $0, thumbnailUrl: nil) }
                    )
                )
            },
            reviewsStats: nil, stationType: nil, playlistItems: nil,
            hlsDvrStreamUrl: nil
        )
    }

    func test_a_song_has_its_page_under_the_station() {
        XCTAssertEqual(
            StationLink.song(slug: "radio-gosen", songId: 2558)?.absoluteString,
            "https://www.radiocrestin.ro/radio-gosen/melodie/2558/"
        )
        XCTAssertNil(StationLink.song(slug: "radio-gosen", songId: 0))
        XCTAssertNil(StationLink.song(slug: "", songId: 2558))
    }

    func test_sharing_a_station_shares_the_song_heard_on_it() {
        let share = StationShare(station: station())
        XCTAssertEqual(
            share?.url.absoluteString,
            "https://www.radiocrestin.ro/radio-gosen/melodie/2558/"
        )
        XCTAssertEqual(share?.song, .init(title: "Chiar dacă munții", artist: "Diana Scridon"))
        XCTAssertEqual(share?.stationTitle, "Radio Gosen")
    }

    func test_without_a_song_the_station_alone_is_shared() {
        for station in [
            station(song: nil),
            station(song: "  "),
            station(songId: 0),
            // Stations that report no songs name themselves instead
            station(song: "RADIO GOSEN"),
        ] {
            let share = StationShare(station: station)
            XCTAssertEqual(share?.url.absoluteString, "https://www.radiocrestin.ro/radio-gosen/")
            XCTAssertNil(share?.song)
        }
        XCTAssertNil(StationShare(station: station(slug: "")))
    }

    func test_a_song_without_its_artist_names_the_station_alone_under_it() {
        XCTAssertEqual(
            ShareSheet.songByline(artist: "Diana Scridon", station: "Radio Gosen"),
            "Diana Scridon · Radio Gosen"
        )
        XCTAssertEqual(ShareSheet.songByline(artist: "", station: "Radio Gosen"), "Radio Gosen")
        XCTAssertEqual(StationShare(station: station(artist: nil))?.song?.artist, "")
    }
}
