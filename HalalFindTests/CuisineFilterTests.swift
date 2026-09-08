import XCTest
@testable import HalalFind

/// Guards the cuisine filter against the drift that shipped in the hardcoded
/// `MockData.cuisineTypes` list: options that matched no restaurant (tapping one
/// showed an empty screen) and real cuisine values with no option at all, which
/// left those listings unreachable by any filter.
@MainActor
final class CuisineFilterTests: XCTestCase {

    private func restaurant(_ name: String, cuisine: String?) -> Restaurant {
        Restaurant(
            id: UUID(), name: name, address: "test", phone: nil,
            latitude: 41.8781, longitude: -87.6298,
            halalStatus: .fullyHalal, certificationType: nil,
            alcoholServed: false, sharedKitchen: false,
            halalDishes: [], cuisineType: cuisine, priceRange: nil,
            verifiedBy: nil, confidenceScore: 1.0,
            website: nil, notes: nil, reportCount: 0, lastVerifiedDate: nil
        )
    }

    private func store(_ restaurants: [Restaurant]) -> RestaurantStore {
        let s = RestaurantStore()
        s.allRestaurants = restaurants
        return s
    }

    // MARK: - No dead options

    /// The core regression: every offered option must match at least one
    /// restaurant. A user must never tap a cuisine and get an empty list.
    func testEveryOfferedCuisineMatchesAtLeastOneRestaurant() {
        let s = store([
            restaurant("A", cuisine: "Pakistani"),
            restaurant("B", cuisine: "Turkish"),
            restaurant("C", cuisine: "American / Chicken"),
            restaurant("D", cuisine: nil)
        ])

        XCTAssertFalse(s.availableCuisines.isEmpty)
        for cuisine in s.availableCuisines {
            s.filters.cuisineType = cuisine
            XCTAssertFalse(
                s.filteredRestaurants.isEmpty,
                "Cuisine '\(cuisine)' is offered in the filter but matches no restaurant"
            )
        }
    }

    // MARK: - No unreachable listings

    /// Any restaurant that has a cuisine must be selectable by that cuisine.
    /// "American / Chicken" was one of 13 real values the hardcoded list omitted.
    func testEveryRestaurantCuisineIsOffered() {
        let s = store([
            restaurant("A", cuisine: "American / Chicken"),
            restaurant("B", cuisine: "Israeli / Middle Eastern"),
            restaurant("C", cuisine: "Persian")
        ])

        for r in s.allRestaurants {
            guard let cuisine = r.cuisineType else { continue }
            XCTAssertTrue(
                s.availableCuisines.contains(cuisine),
                "Restaurant '\(r.name)' has cuisine '\(cuisine)' that no filter option offers"
            )
        }
    }

    // MARK: - Hygiene

    func testCuisinesAreDeduplicatedAndSorted() {
        let s = store([
            restaurant("A", cuisine: "Turkish"),
            restaurant("B", cuisine: "Pakistani"),
            restaurant("C", cuisine: "Turkish")
        ])
        // Duplicates would be undefined behavior in ForEach(id: \.self).
        XCTAssertEqual(s.availableCuisines, ["Pakistani", "Turkish"])
    }

    func testBlankAndWhitespaceCuisinesAreNotOffered() {
        let s = store([
            restaurant("A", cuisine: "Pakistani"),
            restaurant("B", cuisine: ""),
            restaurant("C", cuisine: "   "),
            restaurant("D", cuisine: nil)
        ])
        XCTAssertEqual(s.availableCuisines, ["Pakistani"])
    }

    func testNoCuisineDataMeansNoOptions() {
        let s = store([restaurant("A", cuisine: nil)])
        XCTAssertTrue(s.availableCuisines.isEmpty)
    }

    // MARK: - Filtering still works

    func testSelectingCuisineNarrowsToThatCuisineOnly() {
        let s = store([
            restaurant("A", cuisine: "Pakistani"),
            restaurant("B", cuisine: "Turkish"),
            restaurant("C", cuisine: "Pakistani")
        ])
        s.filters.cuisineType = "Pakistani"
        XCTAssertEqual(s.filteredRestaurants.map(\.name).sorted(), ["A", "C"])
    }

    func testNilCuisineFilterReturnsEverything() {
        let s = store([
            restaurant("A", cuisine: "Pakistani"),
            restaurant("B", cuisine: nil)
        ])
        s.filters.cuisineType = nil
        XCTAssertEqual(s.filteredRestaurants.count, 2)
    }
}
