import XCTest
@testable import RadioCrestinTV

/// The catalog the app ships (`Resources/bundled-catalog.json`, refreshed
/// with `scripts/update_bundled_catalog.py`): it decodes, every station in
/// it can play, and it carries nothing that goes stale.
@MainActor
final class BundledCatalogTests: XCTestCase {

    private func shippedFile() throws -> Data {
        let url = try XCTUnwrap(
            StationCatalogCache.appBundledFileURL, "bundled-catalog.json is not in the app"
        )
        return try Data(contentsOf: url)
    }

    func test_the_shipped_catalog_decodes() throws {
        let catalog = try XCTUnwrap(StationCatalogCache.app.loadBundled())

        XCTAssertGreaterThan(catalog.stations.count, 10)
        XCTAssertEqual(Set(catalog.stations.map(\.id)).count, catalog.stations.count)
        XCTAssertFalse(catalog.groups.isEmpty)
    }

    func test_every_shipped_station_has_something_to_play() throws {
        let catalog = try XCTUnwrap(StationCatalogCache.app.loadBundled())

        for station in catalog.stations {
            switch station.kind {
            case .radio, .tv:
                let playable = station.orderedStreams.filter { stream in
                    let url = AudioPlayer.trackedURL(for: stream.streamUrl)
                    return ["http", "https"].contains(url?.scheme ?? "")
                        && url?.host?.isEmpty == false
                }
                XCTAssertFalse(playable.isEmpty, "\(station.slug) has no stream to play")
            case .playlist:
                XCTAssertFalse(station.playableItems.isEmpty, "\(station.slug) has no item to play")
            }
        }
    }

    func test_the_shipped_catalog_shows_only_what_the_apple_tv_may_show() throws {
        let raw = try JSONDecoder().decode(StationCatalog.self, from: shippedFile())

        XCTAssertTrue(raw.stations.allSatisfy(\.showsOnAppleTV))
    }

    func test_the_shipped_catalog_carries_nothing_that_goes_stale() throws {
        let json = try XCTUnwrap(
            JSONSerialization.jsonObject(with: shippedFile()) as? [String: Any]
        )
        let stations = try XCTUnwrap(json["stations"] as? [[String: Any]])
        let stale = ["now_playing", "uptime", "total_listeners", "reviews_stats", "reviews"]

        for station in stations {
            XCTAssertEqual(
                Set(station.keys).intersection(stale), [],
                "\(station["slug"] ?? "?")"
            )
        }
    }

    func test_its_categories_name_only_shipped_stations() throws {
        let catalog = try XCTUnwrap(StationCatalogCache.app.loadBundled())
        let ids = Set(catalog.stations.map(\.id))

        for group in catalog.groups {
            XCTAssertTrue(group.stationIds.isSubset(of: ids), group.slug)
        }
    }
}
