import XCTest
@testable import HalalFind

/// Model-level behavior added with the 2026-09 data refresh: the soft
/// `is_closed` flag (hides closed places from discovery, keeps them in Saved)
/// and the street line shown on list rows.
final class RestaurantModelTests: XCTestCase {

    /// Decode from the same JSON shape PostgREST returns, so CodingKeys are exercised.
    private func decode(_ extra: String = "", address: String = "2301 W Devon Ave, Chicago, IL 60659") throws -> Restaurant {
        let json = """
        {
          "id": "6F9619FF-8B86-D011-B42D-00C04FC964FF",
          "name": "Test Kabab",
          "address": "\(address)",
          "latitude": 41.99, "longitude": -87.69,
          "halal_status": "fully_halal",
          "alcohol_served": false, "shared_kitchen": false,
          "halal_dishes": [], "confidence_score": 0.9, "report_count": 0\(extra)
        }
        """
        return try JSONDecoder().decode(Restaurant.self, from: Data(json.utf8))
    }

    func testMissingIsClosedDecodesAsOpen() throws {
        // A DB without the column, an old cache, or sample data → open.
        let r = try decode()
        XCTAssertNil(r.isClosed)
        XCTAssertTrue(r.isOpenForBusiness)
    }

    func testIsClosedTrueHidesFromDiscovery() throws {
        let closed = try decode(", \"is_closed\": true")
        let open = try decode(", \"is_closed\": false")
        XCTAssertFalse(closed.isOpenForBusiness)
        XCTAssertTrue(open.isOpenForBusiness)
        XCTAssertEqual(Restaurant.openListings([closed, open]).count, 1)
    }

    func testClosedFlagNeverChangesHalalStatus() throws {
        let closed = try decode(", \"is_closed\": true")
        XCTAssertEqual(closed.halalStatus, .fullyHalal)
    }

    func testStreetLineIsFirstAddressComponent() throws {
        XCTAssertEqual(try decode().streetLine, "2301 W Devon Ave")
    }

    func testStreetLineFallsBackToWholeAddressWithoutComma() throws {
        XCTAssertEqual(try decode(address: "Devon Avenue").streetLine, "Devon Avenue")
    }

    func testIsClosedRoundTripsThroughCache() throws {
        // RestaurantStore caches the last good fetch as JSON; the flag must survive.
        let closed = try decode(", \"is_closed\": true")
        let data = try JSONEncoder().encode([closed])
        let back = try JSONDecoder().decode([Restaurant].self, from: data)
        XCTAssertEqual(back.first?.isClosed, true)
    }
}
