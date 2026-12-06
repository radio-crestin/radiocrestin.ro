import TVServices

/// The Top Shelf: Apple TV's home screen shows it above the top row while
/// the app's icon there has the focus. It lists the listener's favorite
/// stations, then those played lately (`TopShelfStations`, which the app
/// saves), each its logo and its name; a press on one, or Play, opens the
/// app playing it (`StationDeepLink`).
///
/// With neither, it gives no content, and the system shows the static Top
/// Shelf picture of the App Icon assets, as before.
///
/// The square items carry a title only: the sectioned style has no line
/// for the song, and the carousel style, which has one, wants pictures
/// 16:9 and full screen, not logos.
final class ContentProvider: TVTopShelfContentProvider {
    override func loadTopShelfContent(
        completionHandler: @escaping (TVTopShelfContent?) -> Void
    ) {
        let stations = TopShelfStore().load()
        let sections = [
            Self.section("Favorite", stations.favorites),
            Self.section("Ascultate recent", stations.recents),
        ].compactMap { $0 }
        completionHandler(
            sections.isEmpty ? nil : TVTopShelfSectionedContent(sections: sections)
        )
    }

    private static func section(
        _ title: String,
        _ stations: [TopShelfStation]
    ) -> TVTopShelfItemCollection<TVTopShelfSectionedItem>? {
        let items = stations.compactMap(item(for:))
        guard !items.isEmpty else { return nil }
        let section = TVTopShelfItemCollection(items: items)
        section.title = title
        return section
    }

    private static func item(for station: TopShelfStation) -> TVTopShelfSectionedItem? {
        guard let link = StationDeepLink.url(slug: station.slug) else { return nil }
        let item = TVTopShelfSectionedItem(identifier: station.slug)
        item.title = station.title
        item.imageShape = .square
        if let logo = station.logoURL {
            let points = TVTopShelfSectionedContent.imageSize(for: .square).width
            item.setImageURL(ArtworkURL.sized(logo, pixels: points), for: .screenScale1x)
            item.setImageURL(ArtworkURL.sized(logo, pixels: points * 2), for: .screenScale2x)
        }
        // Play on the remote and a press on the item do the same: play.
        item.displayAction = TVTopShelfAction(url: link)
        item.playAction = TVTopShelfAction(url: link)
        return item
    }
}
