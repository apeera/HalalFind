import XCTest
@testable import HalalFind

/// The cuisine picker is driven by live data (`Restaurant.cuisineTypes(in:)`)
/// instead of a hardcoded list, so every DB value is selectable and no cuisine
/// is offered that returns zero results. These pin the helper's contract:
/// trimmed, non-empty, de-duplicated (the pickers use `ForEach(id: \.self)`,
/// where duplicate ids are undefined behavior) and case-insensitively sorted.
final class CuisineListTests: XCTestCase {

    /// Decode from the same JSON shape PostgREST returns, so CodingKeys are exercised.
    /// A nil cuisine omits the key entirely (a row the refresh script hasn't filled).
    private func makeRestaurant(cuisine: String?) throws -> Restaurant {
        var cuisineField = ""
        if let cuisine {
            // JSON-escape: fixture values deliberately carry \n/\t whitespace,
            // which is invalid unescaped inside a JSON string literal.
            let escaped = cuisine
                .replacingOccurrences(of: "\\", with: "\\\\")
                .replacingOccurrences(of: "\"", with: "\\\"")
                .replacingOccurrences(of: "\n", with: "\\n")
                .replacingOccurrences(of: "\t", with: "\\t")
            cuisineField = ", \"cuisine_type\": \"\(escaped)\""
        }
        let json = """
        {
          "id": "6F9619FF-8B86-D011-B42D-00C04FC964FF",
          "name": "Test Kabab",
          "address": "2301 W Devon Ave, Chicago, IL 60659",
          "latitude": 41.99, "longitude": -87.69,
          "halal_status": "fully_halal",
          "alcohol_served": false, "shared_kitchen": false,
          "halal_dishes": [], "confidence_score": 0.9, "report_count": 0\(cuisineField)
        }
        """
        return try JSONDecoder().decode(Restaurant.self, from: Data(json.utf8))
    }

    private func cuisines(_ values: [String?]) throws -> [String] {
        let restaurants = try values.map { try makeRestaurant(cuisine: $0) }
        return Restaurant.cuisineTypes(in: restaurants)
    }

    func testEmptyInputProducesEmptyList() {
        XCTAssertTrue(Restaurant.cuisineTypes(in: []).isEmpty)
    }

    func testDuplicatesAreRemoved() throws {
        // ForEach(id: \.self) breaks on duplicate ids — this is the guard.
        let result = try cuisines(["Pakistani", "Pakistani", "Indian", "Pakistani"])
        XCTAssertEqual(result, ["Indian", "Pakistani"])
        XCTAssertEqual(Set(result).count, result.count)
    }

    func testValuesAreTrimmedAndTrimmingCollapsesDuplicates() throws {
        let result = try cuisines(["  Turkish ", "Turkish", "\nAfghan\t"])
        XCTAssertEqual(result, ["Afghan", "Turkish"])
    }

    func testNilAndEmptyValuesAreSkipped() throws {
        let result = try cuisines([nil, "", "   ", "Middle Eastern", nil])
        XCTAssertEqual(result, ["Middle Eastern"])
    }

    func testSortIsCaseInsensitive() throws {
        let result = try cuisines(["persian", "Bakery / Desserts", "afghan", "Turkish"])
        XCTAssertEqual(result, ["afghan", "Bakery / Desserts", "persian", "Turkish"])
    }

    func testLiveValuesOutsideTheStaticListAreIncluded() throws {
        // The whole point: a DB value the hardcoded list never had must appear.
        let result = try cuisines(["Uyghur"])
        XCTAssertEqual(result, ["Uyghur"])
        XCTAssertFalse(MockData.cuisineTypes.contains("Uyghur"))
    }

    func testStaticFallbackListHasNoDuplicates() {
        // MockData.cuisineTypes is the fallback feeding the same ForEach(id: \.self).
        XCTAssertEqual(Set(MockData.cuisineTypes).count, MockData.cuisineTypes.count)
    }
}
