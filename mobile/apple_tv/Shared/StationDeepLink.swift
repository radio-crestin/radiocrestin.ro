import Foundation

/// `radiocrestin://<slug>` links, which open the app on a station and
/// play it. The Top Shelf's items open them; the phone app's widgets and
/// the Android TV channel use the same form, the slug as the host.
enum StationDeepLink {
    static let scheme = "radiocrestin"

    static func url(slug: String) -> URL? {
        guard !slug.isEmpty else { return nil }
        return URL(string: "\(scheme)://\(slug)")
    }

    /// The station's slug in `url`; nil for another link, or one that
    /// names no station (a bare `radiocrestin://` opens the app only).
    /// Also takes the slug as the path (`radiocrestin:///<slug>`), which
    /// URL builders produce when the host is left out.
    static func slug(in url: URL) -> String? {
        guard url.scheme?.lowercased() == scheme else { return nil }
        let host = url.host(percentEncoded: false) ?? ""
        let slug = host.isEmpty
            ? url.pathComponents.first { $0 != "/" } ?? ""
            : host
        return slug.isEmpty ? nil : slug
    }
}
