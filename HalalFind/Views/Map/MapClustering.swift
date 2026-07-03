import SwiftUI
import MapKit

// SwiftUI's Map has no native clustering (MKClusterAnnotation is MKMapView-only),
// so we grid-thin: bucket restaurants into cells sized relative to the visible
// span and collapse multi-restaurant cells into a count bubble. Zooming in
// shrinks the cells until every pin stands alone.

struct MapCluster: Identifiable {
    let id: String
    let coordinate: CLLocationCoordinate2D
    let restaurants: [Restaurant]

    var count: Int { restaurants.count }
    /// Non-nil when this "cluster" is a single restaurant → render a normal pin.
    var single: Restaurant? { restaurants.count == 1 ? restaurants.first : nil }
}

enum MapClustering {
    /// Below this zoom span, show every pin individually — at block level the
    /// slight overlaps are legible and users expect to see each spot.
    static let minClusterSpan: CLLocationDegrees = 0.012
    /// Grid resolution: how many cells across the visible region.
    private static let cellsAcross: Double = 6.5

    /// `pinned` (the selected restaurant) always gets its own pin so an open
    /// card never has its pin swallowed by a cluster mid-zoom.
    static func clusters(
        for restaurants: [Restaurant],
        span: MKCoordinateSpan,
        pinned: Restaurant? = nil
    ) -> [MapCluster] {
        guard span.latitudeDelta > minClusterSpan else {
            return restaurants.map(Self.singleCluster)
        }

        let cellLat = max(span.latitudeDelta / cellsAcross, 0.0001)
        let cellLng = max(span.longitudeDelta / cellsAcross, 0.0001)

        var buckets: [String: [Restaurant]] = [:]
        var pinnedCluster: MapCluster?
        for restaurant in restaurants {
            if restaurant.id == pinned?.id {
                pinnedCluster = singleCluster(restaurant)
                continue
            }
            let row = Int((restaurant.latitude / cellLat).rounded(.down))
            let col = Int((restaurant.longitude / cellLng).rounded(.down))
            buckets["\(row)|\(col)", default: []].append(restaurant)
        }

        var result: [MapCluster] = buckets.map { key, members in
            if members.count == 1, let only = members.first {
                return singleCluster(only)
            }
            let lat = members.map(\.latitude).reduce(0, +) / Double(members.count)
            let lng = members.map(\.longitude).reduce(0, +) / Double(members.count)
            return MapCluster(
                id: "cell-\(key)",
                coordinate: CLLocationCoordinate2D(latitude: lat, longitude: lng),
                restaurants: members
            )
        }
        if let pinnedCluster { result.append(pinnedCluster) }
        // Stable order so SwiftUI diffs cleanly across camera changes.
        return result.sorted { $0.id < $1.id }
    }

    private static func singleCluster(_ restaurant: Restaurant) -> MapCluster {
        MapCluster(id: restaurant.id.uuidString, coordinate: restaurant.coordinate, restaurants: [restaurant])
    }
}

/// Count bubble for a collapsed cluster. Deliberately NEUTRAL (material, primary
/// text): a mixed cluster must never imply a halal status — color stays reserved
/// for individual verified pins.
struct ClusterBubbleView: View {
    let count: Int

    var body: some View {
        Text("\(count)")
            .font(.hfDisplay(.subheadline, .bold))
            .foregroundStyle(.primary)
            .frame(minWidth: 36, minHeight: 36)
            .background(.regularMaterial, in: Circle())
            .overlay(Circle().stroke(Color.green.opacity(0.45), lineWidth: 1.5))
            .shadow(color: .black.opacity(0.12), radius: 4, y: 2)
            .contentShape(Circle().inset(by: -6))
            .accessibilityLabel("\(count) restaurants — zoom in to see them")
            .accessibilityAddTraits(.isButton)
    }
}

#Preview {
    HStack(spacing: 16) {
        ClusterBubbleView(count: 7)
        ClusterBubbleView(count: 23)
        ClusterBubbleView(count: 148)
    }
    .padding()
}
