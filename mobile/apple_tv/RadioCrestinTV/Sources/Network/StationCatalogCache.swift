import Foundation

/// The last public catalog the API sent, kept for the next launch. The
/// home screen then shows at once, and the app stays usable while the API
/// is down: the streams are served from other hosts. The startup refresh
/// replaces it as soon as the API answers. Mirrors the phone's startup
/// cache (`StationDataService._cacheStationsData`).
///
/// It lives in the Caches directory: tvOS keeps only about 500 KB of
/// UserDefaults for an app. tvOS may purge Caches; a launch without the
/// file starts as it always did, on the loading screen.
///
/// Songs are left out. A song describes the moment of the save, and a
/// launch must never show an old session's song as playing now.
///
/// The categories are saved with the stations, so the home screen opens
/// with its rows in place.
struct StationCatalogCache {
    /// Where the catalog is kept. Nil keeps nothing.
    let fileURL: URL?

    init(fileURL: URL? = Self.defaultFileURL) {
        self.fileURL = fileURL
    }

    static let defaultFileURL: URL? = FileManager.default
        .urls(for: .cachesDirectory, in: .userDomainMask).first?
        .appendingPathComponent("station-catalog.json")

    /// The saved catalog. Nil when there is none: a first launch, a purged
    /// cache, or a save that no longer decodes into `Station`.
    ///
    /// Versions before the categories saved the stations alone, as a bare
    /// list: such a save loads without categories, and the first refresh
    /// brings them.
    func load() -> StationCatalog? {
        guard let fileURL,
              let data = try? Data(contentsOf: fileURL)
        else { return nil }
        let decoder = JSONDecoder()
        let catalog = (try? decoder.decode(StationCatalog.self, from: data))
            ?? (try? decoder.decode([Station].self, from: data))
                .map { StationCatalog(stations: $0) }
        guard let catalog, !catalog.stations.isEmpty else { return nil }
        return catalog
    }

    /// Replaces the saved catalog with `catalog`, without its songs.
    /// `@concurrent` so the encoding and the write never run on the
    /// caller's actor (the main one), whatever the module's concurrency
    /// settings make of a plain `nonisolated async` function.
    @concurrent
    func save(_ catalog: StationCatalog) async {
        guard let fileURL, !catalog.stations.isEmpty,
              let data = try? JSONEncoder().encode(catalog.withoutSongs)
        else { return }
        try? data.write(to: fileURL, options: .atomic)
    }
}
