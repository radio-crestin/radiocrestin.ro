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
}
