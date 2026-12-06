import Foundation

/// Links to a station on radiocrestin.ro, for the QR codes the TV shows.
///
/// The phone apps open them (Android app links, iOS universal links): a
/// station's page plays the station, and `?item=<id>` starts a playlist at
/// that item. A phone without the app opens the website, which sends a
/// YouTube clip's link on to YouTube (`yt` / `ytlist`, see the website's
/// `BaseLayout`), since the website plays no playlists.
enum StationLink {
    private static let site = "https://www.radiocrestin.ro"

    /// The station's page, in the trailing-slash form the site serves
    /// without a redirect.
    static func page(slug: String) -> URL? {
        guard !slug.isEmpty else { return nil }
        return URL(string: "\(site)/\(slug)/")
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
