import XCTest
import MapKit
@testable import HalalFind

final class MapClusteringTests: XCTestCase {

    private func restaurant(_ name: String, lat: Double, lng: Double,
                            status: HalalStatus = .fullyHalal) -> Restaurant {
        Restaurant(
            id: UUID(), name: name, address: "test", phone: nil,
            latitude: lat, longitude: lng,
            halalStatus: status, certificationType: nil,
            alcoholServed: false, sharedKitchen: false,
            halalDishes: [], cuisineType: nil, priceRange: nil,
            verifiedBy: nil, confidenceScore: 1.0,
            website: nil, notes: nil, reportCount: 0, lastVerifiedDate: nil
        )
    }

    // MARK: - Zoomed in: never cluster

    func testBelowMinSpanEveryPinIsSingle() {
        // Two spots on the same block — at street zoom both must render as pins.
        let spots = [
            restaurant("A", lat: 41.8781, lng: -87.6298),
            restaurant("B", lat: 41.8782, lng: -87.6299)
        ]
        let span = MKCoordinateSpan(latitudeDelta: 0.01, longitudeDelta: 0.01)
        let clusters = MapClustering.clusters(for: spots, span: span)
        XCTAssertEqual(clusters.count, 2)
        XCTAssertTrue(clusters.allSatisfy { $0.single != nil })
    }

    // MARK: - Zoomed out: nearby pins collapse

    func testCityZoomCollapsesSameBlockIntoOneBubble() {
        let spots = [
            restaurant("A", lat: 41.8781, lng: -87.6298),
            restaurant("B", lat: 41.8782, lng: -87.6299),
            restaurant("C", lat: 41.8783, lng: -87.6297)
        ]
        let span = MKCoordinateSpan(latitudeDelta: 0.3, longitudeDelta: 0.3)
        let clusters = MapClustering.clusters(for: spots, span: span)
        XCTAssertEqual(clusters.count, 1)
        XCTAssertEqual(clusters.first?.count, 3)
        XCTAssertNil(clusters.first?.single, "a multi-restaurant cell must not render as a single pin")
    }

    func testDistantRestaurantsStaySeparateAtCityZoom() {
        // Devon Ave vs Bridgeview — ~30km apart, must never merge.
        let spots = [
            restaurant("Devon", lat: 41.9976, lng: -87.6870),
            restaurant("Bridgeview", lat: 41.7441, lng: -87.7979)
        ]
        let span = MKCoordinateSpan(latitudeDelta: 0.3, longitudeDelta: 0.3)
        let clusters = MapClustering.clusters(for: spots, span: span)
        XCTAssertEqual(clusters.count, 2)
    }

    // MARK: - No restaurant may vanish

    func testClusterMembersSumToInputCount() {
        let spots = (0..<50).map { i in
            restaurant("R\(i)", lat: 41.6 + Double(i) * 0.011, lng: -87.9 + Double(i % 7) * 0.037)
        }
        let span = MKCoordinateSpan(latitudeDelta: 0.6, longitudeDelta: 0.6)
        let clusters = MapClustering.clusters(for: spots, span: span)
        let total = clusters.reduce(0) { $0 + $1.count }
        XCTAssertEqual(total, spots.count, "clustering must never drop or duplicate a restaurant")
    }

    // MARK: - Selected pin survives clustering

    func testPinnedRestaurantIsAlwaysItsOwnPin() {
        let spots = [
            restaurant("A", lat: 41.8781, lng: -87.6298),
            restaurant("B", lat: 41.8782, lng: -87.6299),
            restaurant("C", lat: 41.8783, lng: -87.6297)
        ]
        let span = MKCoordinateSpan(latitudeDelta: 0.3, longitudeDelta: 0.3)
        let clusters = MapClustering.clusters(for: spots, span: span, pinned: spots[1])
        let singles = clusters.compactMap(\.single)
        XCTAssertTrue(singles.contains(spots[1]), "the selected restaurant's pin must never be swallowed")
        XCTAssertEqual(clusters.reduce(0) { $0 + $1.count }, 3)
    }

    // MARK: - Stable identity across camera changes

    func testClusterOrderIsStable() {
        let spots = (0..<20).map { i in
            restaurant("R\(i)", lat: 41.7 + Double(i) * 0.02, lng: -87.8 + Double(i % 5) * 0.05)
        }
        let span = MKCoordinateSpan(latitudeDelta: 0.4, longitudeDelta: 0.4)
        let a = MapClustering.clusters(for: spots, span: span).map(\.id)
        let b = MapClustering.clusters(for: spots, span: span).map(\.id)
        XCTAssertEqual(a, b, "same input must produce identically-ordered clusters (SwiftUI diffing)")
    }
}
