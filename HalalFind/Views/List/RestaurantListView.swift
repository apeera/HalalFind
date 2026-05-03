import SwiftUI

private extension Array where Element == Restaurant {
    func sortedByDistance(using locationService: LocationService) -> [Restaurant] {
        guard locationService.userLocation != nil else { return self }
        return sorted { lhs, rhs in
            let distLhs = locationService.distance(to: lhs) ?? .greatestFiniteMagnitude
            let distRhs = locationService.distance(to: rhs) ?? .greatestFiniteMagnitude
            return distLhs < distRhs
        }
    }
}

struct RestaurantListView: View {
    @Environment(RestaurantStore.self) private var store
    @Environment(LocationService.self) private var locationService

    var body: some View {
        @Bindable var store = store
        Group {
            if store.isLoading {
                ProgressView("Loading restaurants...")
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if store.filteredRestaurants.isEmpty {
                emptyState
            } else {
                List(store.filteredRestaurants.sortedByDistance(using: locationService)) { restaurant in
                    NavigationLink(destination: RestaurantDetailView(restaurant: restaurant)) {
                        RestaurantRowView(
                            restaurant: restaurant,
                            distance: locationService.formattedDistance(to: restaurant)
                        )
                    }
                    .listRowInsets(EdgeInsets(top: 8, leading: 16, bottom: 8, trailing: 16))
                }
                .listStyle(.plain)
            }
        }
        .searchable(text: $store.searchText, prompt: "Search restaurants...")
    }

    private var emptyState: some View {
        VStack(spacing: 16) {
            Image(systemName: "magnifyingglass")
                .font(.system(size: 48))
                .foregroundStyle(.secondary)
            Text("No restaurants found")
                .font(.headline)
            Text("Try adjusting your search or filters")
                .font(.subheadline)
                .foregroundStyle(.secondary)
            Button("Clear Filters") { store.resetFilters() }
                .buttonStyle(.bordered)
                .tint(.green)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}
