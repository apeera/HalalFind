import SwiftUI

struct SavedListView: View {
    @Environment(RestaurantStore.self) private var store
    @Environment(AuthService.self) private var auth
    @Environment(LocationService.self) private var locationService
    @State private var showAuthPrompt = false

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
        .sheet(isPresented: $showAuthPrompt) {
            AuthPromptView()
        }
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
        ContentUnavailableView {
            Label("No Saved Restaurants", systemImage: "heart")
        } description: {
            Text(auth.isSignedIn
                 ? "Tap the heart on any restaurant to save it here."
                 : "Sign in to save your favorite halal spots and sync them across devices.")
        } actions: {
            if !auth.isSignedIn {
                Button {
                    showAuthPrompt = true
                } label: {
                    Label("Sign in to save", systemImage: "person.crop.circle")
                }
                .buttonStyle(.borderedProminent)
                .tint(.hfHalal)
            }
        }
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
