import XCTest
@testable import RadioCrestinTV

/// The links that hand a playlist's YouTube clip to the YouTube app.
final class YouTubeLinkTests: XCTestCase {

    private func item(type: String, url: String) -> PlaylistItem {
        PlaylistItem(
            id: 1, order: 1, type: type, url: url, title: "Clip",
            thumbnailUrl: nil, durationSeconds: nil
        )
    }

    func test_a_video_is_tried_with_the_watch_link_then_the_short_form() {
        let urls = YouTubeLink.appURLs(
            for: item(type: "youtube",
                      url: "https://www.youtube.com/watch?v=X3RvK_bJris")
        )
        XCTAssertEqual(urls.map(\.absoluteString), [
            "youtube://www.youtube.com/watch?v=X3RvK_bJris",
            "youtube://watch/X3RvK_bJris",
        ])
    }

    func test_a_playlist_opens_by_its_list_id() {
        let urls = YouTubeLink.appURLs(
            for: item(type: "youtube_playlist",
                      url: "https://www.youtube.com/playlist?list=PLC77007E23FF423C6")
        )
        XCTAssertEqual(urls.map(\.absoluteString), [
            "youtube://www.youtube.com/playlist?list=PLC77007E23FF423C6",
        ])
    }

    func test_every_kind_of_video_link_gives_its_id() {
        let links = [
            "https://www.youtube.com/watch?v=M7lc1UVf-VE&t=30s",
            "https://youtube.com/watch?feature=share&v=M7lc1UVf-VE",
            "https://m.youtube.com/watch?v=M7lc1UVf-VE",
            "https://youtu.be/M7lc1UVf-VE?si=abc",
            "https://www.youtube.com/live/M7lc1UVf-VE",
            "https://www.youtube.com/shorts/M7lc1UVf-VE",
            "https://www.youtube.com/embed/M7lc1UVf-VE",
        ]
        for link in links {
            XCTAssertEqual(YouTubeLink.videoId(in: link), "M7lc1UVf-VE", link)
        }
    }

    func test_links_that_are_not_youtube_videos_give_no_id() {
        let links = [
            "https://example.com/watch?v=M7lc1UVf-VE",
            "https://www.youtube.com/channel/UC123",
            "https://www.youtube.com/watch",
            "https://www.youtube.com/watch?v=bad/id",
            "not a link",
        ]
        for link in links {
            XCTAssertNil(YouTubeLink.videoId(in: link), link)
        }
    }

    func test_audio_and_video_items_have_no_youtube_link() {
        XCTAssertTrue(YouTubeLink.appURLs(
            for: item(type: "video", url: "https://example.com/a.mp4")
        ).isEmpty)
        XCTAssertFalse(
            item(type: "audio", url: "https://example.com/a.mp3").isYouTube
        )
        XCTAssertTrue(
            item(type: "YouTube", url: "https://youtu.be/abc").isYouTube
        )
    }
}
