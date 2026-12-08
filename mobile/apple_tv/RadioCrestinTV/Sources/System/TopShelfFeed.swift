import Combine
import Foundation
import TVServices

/// Keeps the Top Shelf (see `ContentProvider` in the extension) listing
/// the favorites and the stations played lately, as the app has them,
/// without the stations the listener hid.
///
/// The stations are republished at every metadata merge; the shelf takes
/// only their names and logos, so it is saved, and the system asked to
/// reload it, only when one of those or either list changes.
@MainActor
final class TopShelfFeed {
    private let store: TopShelfStore
    private let shelfChanged: () -> Void
    private var subscription: AnyCancellable?

    init(
        store: TopShelfStore = TopShelfStore(),
        shelfChanged: @escaping () -> Void = {
            TVTopShelfContentProvider.topShelfContentDidChange()
        }
    ) {
        self.store = store
        self.shelfChanged = shelfChanged
    }

    /// Follows `appState` from now on; later calls do nothing.
    func follow(_ appState: AppState) {
        guard subscription == nil else { return }
        subscription = Publishers.CombineLatest4(
            appState.$favorites, appState.$recentSlugs, appState.$stations,
            appState.$stationFilter.combineLatest(appState.$homeDisplay)
        )
        // Before the first catalog nothing is known: the shelf saved
        // last stays.
        .filter { _, _, stations, _ in !stations.isEmpty }
        // The stations the listener hid stay off the shelf, favorites
        // or not (see `StationFilter`), and the favorites with their
        // category, when the home screen leaves it out (`HomeDisplay`).
        .map { favorites, recents, stations, choice in
            let (filter, display) = choice
            return TopShelfStations(
                favorites: display.showsFavorites ? favorites.slugs : [],
                recents: recents,
                among: filter.apply(stations)
            )
        }
        .removeDuplicates()
        // Saved once the lists settle, not in the press that tuned a
        // station in: saving and asking the system to reload the shelf
        // there delayed the frame that showed the station, and every
        // press of a quick run saved a shelf the next one replaced.
        .debounce(for: Self.settle, scheduler: RunLoop.main)
        .sink { [weak self] stations in self?.publish(stations) }
    }

    /// How long the lists stay the same before the shelf is saved.
    static let settle: RunLoop.SchedulerTimeType.Stride = .milliseconds(500)

    func publish(_ stations: TopShelfStations) {
        if store.save(stations) { shelfChanged() }
    }
}

extension TopShelfStations {
    /// The stations of `favorites` and `recents` (slugs, in their order)
    /// that `stations`, the catalog, lists.
    init(favorites: [String], recents: [String], among stations: [Station]) {
        let bySlug = Dictionary(
            stations.map { ($0.slug, $0) },
            uniquingKeysWith: { first, _ in first }
        )
        let shelved = { (slugs: [String]) in
            slugs.compactMap { bySlug[$0].map(TopShelfStation.init) }
        }
        self.init(favorites: shelved(favorites), recents: shelved(recents))
    }
}

extension TopShelfStation {
    init(_ station: Station) {
        self.init(
            slug: station.slug,
            title: station.title,
            logoURL: station.thumbnailUrl.flatMap { URL(string: $0) }
        )
    }
}
