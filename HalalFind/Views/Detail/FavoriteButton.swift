import SwiftUI

struct FavoriteButton: View {
    let restaurant: Restaurant
    @Environment(RestaurantStore.self) private var store
    @Environment(AuthService.self) private var auth
    @State private var showAuthPrompt = false

    private var isFavorited: Bool { store.isFavorited(restaurant) }

    var body: some View {
        Button {
            if let userID = auth.currentUserID {
                Task { await store.toggleFavorite(restaurant, userID: userID) }
            } else {
                showAuthPrompt = true
            }
        } label: {
            Image(systemName: isFavorited ? "heart.fill" : "heart")
                .foregroundStyle(isFavorited ? .red : .secondary)
                .contentTransition(.symbolEffect(.replace))
        }
        .accessibilityLabel(isFavorited ? "Remove from saved" : "Save restaurant")
        .sheet(isPresented: $showAuthPrompt) {
            AuthPromptView()
        }
        .sensoryFeedback(.impact, trigger: isFavorited)
    }
}
