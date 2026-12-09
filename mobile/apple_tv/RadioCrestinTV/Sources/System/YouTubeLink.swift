import UIKit

/// Opens a playlist's YouTube item in the official YouTube app, which
/// plays it there: tvOS cannot embed YouTube in this app. Also gives the
/// link a song's QR code opens on the phone (`song(title:artist:youtubeUrl:)`).
///
/// YouTube documents no tvOS link format, and the one its app accepts has
/// changed over the years, so the app tries the known forms in turn:
/// `youtube://www.youtube.com/watch?v=<id>` (reported to open the video on
/// a real Apple TV, where `https://` YouTube links are refused), then
/// `youtube://watch/<id>`. Check both on a real Apple TV after a YouTube
/// update: the simulator has no YouTube app.
enum YouTubeLink {
    /// The app links to try for `item`, the likeliest first; none for an
    /// item that is no YouTube video or playlist.
    static func appURLs(for item: PlaylistItem) -> [URL] {
        let candidates: [String]
        switch item.type.lowercased() {
        case "youtube":
            guard let id = videoId(in: item.url) else { return [] }
            return appURLs(forVideo: id)
        case "youtube_playlist":
            guard let id = playlistId(in: item.url) else { return [] }
            candidates = ["youtube://www.youtube.com/playlist?list=\(id)"]
        default:
            return []
        }
        return candidates.compactMap(URL.init(string:))
    }

    /// The app links to try for a song's own video (`video(_:)`); none for
    /// a song without one, whose search the app would not land on.
    static func appURLs(forSong youtubeUrl: String?) -> [URL] {
        guard let video = video(youtubeUrl),
              let id = videoId(in: video.absoluteString)
        else { return [] }
        return appURLs(forVideo: id)
    }

    private static func appURLs(forVideo id: String) -> [URL] {
        [
            "youtube://www.youtube.com/watch?v=\(id)",
            "youtube://watch/\(id)",
        ].compactMap(URL.init(string:))
    }

    /// Opens `item` in the YouTube app. False when no link opened it: the
    /// app is not installed, or it took none of the forms.
    @MainActor
    static func open(_ item: PlaylistItem) async -> Bool {
        await open(appURLs(for: item))
    }

    /// Opens the first of `urls` the YouTube app takes.
    @MainActor
    static func open(_ urls: [URL]) async -> Bool {
        for url in urls {
            if await UIApplication.shared.open(url) { return true }
        }
        return false
    }

    /// Where the phone that scans a song's code finds it on YouTube: its
    /// own video (`video(_:)`) when the API has one, else the search for
    /// it (`search(title:artist:)`).
    static func song(title: String, artist: String, youtubeUrl: String?) -> URL? {
        video(youtubeUrl) ?? search(title: title, artist: artist)
    }

    /// A song's own video, `https://www.youtube.com/watch?v=<id>`, from the
    /// API's `youtube_url`. Nil when it has none, or one that is not an
    /// `https` YouTube video link with an 11-character id, as every
    /// YouTube video id is: the search is then the better way to it.
    static func video(_ youtubeUrl: String?) -> URL? {
        guard let youtubeUrl,
              URLComponents(string: youtubeUrl)?.scheme?.lowercased() == "https",
              let id = videoId(in: youtubeUrl), id.count == videoIdLength
        else { return nil }
        return URL(string: "https://www.youtube.com/watch?v=\(id)")
    }

    private static let videoIdLength = 11

    /// YouTube's search for a song, "title artist": the phone that scans
    /// it opens the YouTube app on the results.
    static func search(title: String, artist: String) -> URL? {
        var components = URLComponents(string: "https://www.youtube.com/results")
        let query = [title, artist].filter { !$0.isEmpty }.joined(separator: " ")
        components?.queryItems = [URLQueryItem(name: "search_query", value: query)]
        return components?.url
    }

    /// The video id of a `watch?v=`, `youtu.be/`, `/live/`, `/shorts/` or
    /// `/embed/` link.
    static func videoId(in link: String) -> String? {
        guard let components = URLComponents(string: link),
              let host = components.host?.lowercased()
        else { return nil }
        let path = components.path.split(separator: "/").map(String.init)
        if host.hasSuffix("youtu.be") { return validId(path.first) }
        guard host.hasSuffix("youtube.com") else { return nil }
        if path.first == "watch" {
            return validId(queryValue("v", in: components))
        }
        if path.count >= 2, ["live", "shorts", "embed"].contains(path[0]) {
            return validId(path[1])
        }
        return nil
    }

    /// The `list=` id of a YouTube playlist link.
    static func playlistId(in link: String) -> String? {
        guard let components = URLComponents(string: link),
              components.host?.lowercased().hasSuffix("youtube.com") == true
        else { return nil }
        return validId(queryValue("list", in: components))
    }

    private static func queryValue(
        _ name: String,
        in components: URLComponents
    ) -> String? {
        components.queryItems?.first { $0.name == name }?.value
    }

    /// YouTube ids are letters, digits, `-` and `_`: anything else would
    /// change the meaning of the link it goes into.
    private static func validId(_ id: String?) -> String? {
        guard let id, !id.isEmpty,
              id.allSatisfy({ $0.isASCII && ($0.isLetter || $0.isNumber
                  || $0 == "-" || $0 == "_") })
        else { return nil }
        return id
    }
}

extension PlaylistItem {
    var isYouTube: Bool {
        ["youtube", "youtube_playlist"].contains(type.lowercased())
    }
}

extension SongEntry {
    /// The link its QR code opens on the phone: its own video, or the
    /// search for it.
    var youTubeLink: URL? {
        YouTubeLink.song(title: title, artist: artist, youtubeUrl: youtubeUrl)
    }

    /// The link is the song's own video, not a search: the sheet says
    /// "Deschide pe YouTube" rather than "Caută pe YouTube".
    var hasYouTubeVideo: Bool { YouTubeLink.video(youtubeUrl) != nil }
}
