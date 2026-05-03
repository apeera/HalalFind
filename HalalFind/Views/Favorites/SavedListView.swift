import SwiftUI

struct SavedListView: View {
    @Environment(RestaurantStore.self) private var store
    @Environment(AuthService.self) private var auth
    @Environment(LocationService.self) private var locationService

    var body: some View {
        Group {
            if store.favoriteRestaurants.isEmpty {
                emptyState
            } else {
                list
            }
        }
        .navigationTitle("Saved")
        .navigationBarTitleDisplayMode(.large)
    }

    private var list: some View {
        List(store.favoriteRestaurants) { restaurant in
            NavigationLink(value: restaurant) {
                RestaurantRowView(
                    restaurant: restaurant,
                    distance: locationService.formattedDistance(to: restaurant)
                )
            }
        }
        .navigationDestination(for: Restaurant.self) { restaurant in
            RestaurantDetailView(restaurant: restaurant)
        }
    }

    private var emptyState: some View {
        VStack(spacing: 16) {
            Image(systemName: "heart")
                .font(.system(size: 52))
                .foregroundStyle(.secondary)
            Text("No Saved Restaurants")
                .font(.title3)
                .fontWeight(.semibold)
            Text("Tap the heart on any restaurant to save it here.")
                .font(.subheadline)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
                .padding(.horizontal, 32)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

#Preview {
    NavigationStack {
        SavedListView()
            .environment(RestaurantStore())
            .environment(AuthService())
            .environment(LocationService())
    }
}
