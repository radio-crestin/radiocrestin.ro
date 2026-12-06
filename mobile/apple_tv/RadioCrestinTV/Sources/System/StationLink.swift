import Foundation

/// Links to a station on radiocrestin.ro, for the QR codes the TV shows.
///
/// The phone apps open them (Android app links, iOS universal links): a
/// station's page plays the station, and `?item=<id>` starts a playlist at
/// that item. A phone without the app opens the website, which sends a
/// YouTube clip's link on to YouTube (`yt` / `ytlist`, see the website's
/// `BaseLayout`), since the website plays no playlists. A song heard on a
/// station has its own page, `/<slug>/melodie/<id>/`: the station's page
/// with the song above it, its preview the song's (the website's Worker).
enum StationLink {
    private static let site = "https://www.radiocrestin.ro"

    /// The station's page, in the trailing-slash form the site serves
    /// without a redirect.
    static func page(slug: String) -> URL? {
        guard !slug.isEmpty else { return nil }
        return URL(string: "\(site)/\(slug)/")
    }

    /// The page of song `songId` heard on the station.
    static func song(slug: String, songId: Int) -> URL? {
        guard songId > 0, let page = page(slug: slug) else { return nil }
        return URL(string: "melodie/\(songId)/", relativeTo: page)?.absoluteURL
    }

    /// The station's page opening its playlist at `item`.
    static func playlistItem(slug: String, item: PlaylistItem) -> URL? {
        guard let page = page(slug: slug),
              var components = URLComponents(
                  url: page, resolvingAgainstBaseURL: false
              )
        else { return nil }
        var query = [URLQueryItem(name: "item", value: "\(item.id)")]
        if let video = YouTubeLink.videoId(in: item.url) {
            query.append(URLQueryItem(name: "yt", value: video))
        } else if let list = YouTubeLink.playlistId(in: item.url) {
            query.append(URLQueryItem(name: "ytlist", value: list))
        }
        components.queryItems = query
        return components.url
    }
}

/// What sharing a station sends: the song heard on it, on the song's page,
/// or the station's page while no song is known. A station that names
/// itself in place of a song shares the station alone.
struct StationShare: Equatable {
    struct Song: Equatable {
        let title: String
        let artist: String
    }

    let url: URL
    let stationTitle: String
    /// The song heard; nil when the station alone is shared.
    let song: Song?

    /// `station` as shared now. Its song is the one heard: the app's
    /// stations follow the audio's clock. Nil for a station without a slug.
    init?(station: Station) {
        let title = station.songTitle.trimmingCharacters(in: .whitespaces)
        let namesItself = title.caseInsensitiveCompare(station.title) == .orderedSame
        if !title.isEmpty, !namesItself,
           let url = StationLink.song(slug: station.slug, songId: station.songId) {
            self.url = url
            song = Song(
                title: title,
                artist: station.songArtist.trimmingCharacters(in: .whitespaces)
            )
        } else if let url = StationLink.page(slug: station.slug) {
            self.url = url
            song = nil
        } else {
            return nil
        }
        stationTitle = station.title
    }
}
