import XCTest
@testable import RadioCrestinTV

/// `radiocrestin://<slug>` links, which the Top Shelf's items open: the
/// link a station's item carries names that station again.
final class StationDeepLinkTests: XCTestCase {

    func test_a_stations_link_names_its_slug() throws {
        let link = try XCTUnwrap(StationDeepLink.url(slug: "radio-vocea-evangheliei"))

        XCTAssertEqual(link.absoluteString, "radiocrestin://radio-vocea-evangheliei")
        XCTAssertEqual(StationDeepLink.slug(in: link), "radio-vocea-evangheliei")
    }

    func test_no_link_without_a_slug() {
        XCTAssertNil(StationDeepLink.url(slug: ""))
    }

    /// The form a URL builder makes when the host is left out.
    func test_the_slug_is_also_read_from_the_path() throws {
        let link = try XCTUnwrap(URL(string: "radiocrestin:///aripi-spre-cer"))

        XCTAssertEqual(StationDeepLink.slug(in: link), "aripi-spre-cer")
    }

    func test_a_link_naming_no_station_opens_nothing() throws {
        XCTAssertNil(StationDeepLink.slug(in: try XCTUnwrap(URL(string: "radiocrestin://"))))
        XCTAssertNil(StationDeepLink.slug(in: try XCTUnwrap(URL(string: "radiocrestin:///"))))
    }

    func test_other_links_are_not_station_links() throws {
        let web = try XCTUnwrap(URL(string: "https://www.radiocrestin.ro/aripi-spre-cer/"))

        XCTAssertNil(StationDeepLink.slug(in: web))
    }

    func test_the_scheme_is_read_whatever_its_case() throws {
        let link = try XCTUnwrap(URL(string: "RadioCrestin://aripi-spre-cer"))

        XCTAssertEqual(StationDeepLink.slug(in: link), "aripi-spre-cer")
    }
}
