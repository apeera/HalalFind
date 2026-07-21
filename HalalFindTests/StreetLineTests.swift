import XCTest
@testable import HalalFind

/// Guards Restaurant.streetLine — the compact-row address shown so same-name
/// branches read as distinct locations. The comma-less import format
/// ("229 S Wabash Ave Chicago IL 60604") must not leak city/state/zip.
final class StreetLineTests: XCTestCase {

    private func restaurant(address: String) -> Restaurant {
        Restaurant(
            id: UUID(), name: "Test", address: address, phone: nil,
            latitude: 41.88, longitude: -87.63,
            halalStatus: .fullyHalal, certificationType: nil,
            alcoholServed: false, sharedKitchen: false,
            halalDishes: [], cuisineType: nil, priceRange: nil,
            verifiedBy: nil, confidenceScore: 1.0,
            website: nil, notes: nil, reportCount: 0, lastVerifiedDate: nil
        )
    }

    func testCommaAddressUsesStreetPrefix() {
        XCTAssertEqual(
            restaurant(address: "3037 N Clark St, Chicago, IL 60657, USA").streetLine,
            "3037 N Clark St")
    }

    func testCommalessImportStripsCityStateZip() {
        // The bug: this rendered in rows as the entire string.
        XCTAssertEqual(
            restaurant(address: "229 S Wabash Ave Chicago IL 60604").streetLine,
            "229 S Wabash Ave")
    }

    func testSuburbNameIsKept() {
        // Suburbs are informative — only trailing "Chicago" is dropped.
        XCTAssertEqual(
            restaurant(address: "1510 Market St Des Plaines IL 60016").streetLine,
            "1510 Market St Des Plaines")
    }

    func testPlainStreetPassesThrough() {
        XCTAssertEqual(
            restaurant(address: "2014 W Division St").streetLine,
            "2014 W Division St")
    }
}
