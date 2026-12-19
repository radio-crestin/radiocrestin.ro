import CoreGraphics
import Foundation

/// Artwork URLs sized for the slot that shows them.
///
/// The API hands out cdn.radiocrestin.ro URLs with `w=250`: 250 px for a
/// grid card 515 px wide at 4K and for Now Playing's 920 px artwork, so
/// logos looked soft. The CDN resizes on request (the signature covers
/// only the source URL) and never enlarges past the original, so asking
/// for the slot's pixel width costs nothing for small originals.
enum ArtworkURL {
    private static let cdnHost = "cdn.radiocrestin.ro"

    /// Widths round up to a multiple of this, so slots of nearly the same
    /// size share one download and one cached picture.
    private static let widthStep = 100

    /// `url` asking the CDN for a picture `pixels` wide. Other hosts, and
    /// URLs without a width, are left as they are.
    static func sized(_ url: URL, pixels: CGFloat) -> URL {
        guard pixels > 0,
              url.host() == cdnHost,
              var components = URLComponents(
                url: url, resolvingAgainstBaseURL: false
              ),
              let items = components.percentEncodedQueryItems,
              items.contains(where: { $0.name == "w" })
        else { return url }
        let steps = (pixels / CGFloat(widthStep)).rounded(.up)
        let width = String(Int(steps) * widthStep)
        // Percent-encoded items, so the signed `url=` value goes back
        // exactly as it came.
        components.percentEncodedQueryItems = items.map {
            $0.name == "w" ? URLQueryItem(name: "w", value: width) : $0
        }
        return components.url ?? url
    }

    /// `urls` sized for a slot `points` wide on a screen of `scale`.
    static func sized(
        _ urls: [URL],
        points: CGFloat,
        scale: CGFloat
    ) -> [URL] {
        urls.map { sized($0, pixels: points * scale) }
    }
}
