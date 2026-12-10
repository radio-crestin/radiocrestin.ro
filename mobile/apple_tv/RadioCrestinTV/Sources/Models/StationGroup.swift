import Foundation

/// A category of the catalog ("Copii", "Muzica", "Predici"…), as
/// `GET /api/v1/stations` sends it in `station_groups`, next to the
/// stations. The home screen shows one row of stations per category.
///
/// Only the fields the tvOS UI consumes; extra keys on the wire are
/// ignored, as in `Station`.
struct StationGroup: Codable, Identifiable, Hashable {
    let id: Int
    let slug: String
    /// As the admin wrote it, shown as the row's title.
    let name: String
    /// Where the category goes among the others, lowest first.
    let order: Int
    let memberships: [Membership]

    /// One station filed under a category.
    struct Membership: Codable, Hashable {
        let stationId: Int

        enum CodingKeys: String, CodingKey {
            case stationId = "station_id"
        }
    }

    enum CodingKeys: String, CodingKey {
        case id, slug, name, order
        case memberships = "station_to_station_groups"
    }

    var stationIds: Set<Int> {
        Set(memberships.map(\.stationId))
    }
}

/// The public catalog as `/stations` sends it: the stations, and the
/// categories they are filed under.
struct StationCatalog: Codable, Equatable {
    var stations: [Station]
    var groups: [StationGroup]

    init(stations: [Station], groups: [StationGroup] = []) {
        self.stations = stations
        self.groups = groups
    }

    enum CodingKeys: String, CodingKey {
        case stations
        case groups = "station_groups"
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        stations = try container.decode([Station].self, forKey: .stations)
        // The private-station endpoint sends none. Categories that do not
        // decode cost the home screen their rows, never the catalog: the
        // stations then show in one row ("Toate posturile").
        groups = (try? container.decodeIfPresent(
            [StationGroup].self, forKey: .groups
        )) ?? []
    }

    /// The catalog without the stations the Apple TV app may not show
    /// (`Station.showsOnAppleTV`). The categories stay as sent: a row lists
    /// only the stations the catalog has.
    var shownOnAppleTV: StationCatalog {
        StationCatalog(stations: stations.filter(\.showsOnAppleTV), groups: groups)
    }

    /// The catalog without the stations' current songs, for a copy saved
    /// across launches (see `Station.withoutSong`).
    var withoutSongs: StationCatalog {
        StationCatalog(stations: stations.map(\.withoutSong), groups: groups)
    }
}
