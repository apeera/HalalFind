import Foundation
import Combine

@Observable
final class RestaurantStore {
    var allRestaurants: [Restaurant] = []
    var favoriteIDs: Set<UUID> = []
    var isLoading = false
    var errorMessage: String?
    var searchText = ""
    var filters = FilterOptions()

    private let supabaseService = SupabaseService.shared

    var filteredRestaurants: [Restaurant] {
        var results = allRestaurants

        if !searchText.isEmpty {
            results = results.filter {
                $0.name.localizedCaseInsensitiveContains(searchText) ||
                $0.address.localizedCaseInsensitiveContains(searchText) ||
                ($0.cuisineType?.localizedCaseInsensitiveContains(searchText) ?? false)
            }
        }

        results = results.filter { filters.halalStatuses.contains($0.halalStatus) }

        if filters.hideAlcohol {
            results = results.filter { !$0.alcoholServed }
        }

        if filters.hideSharedKitchen {
            results = results.filter { !$0.sharedKitchen }
        }

        if let cuisine = filters.cuisineType {
            results = results.filter { $0.cuisineType == cuisine }
        }

        if !filters.certificationTypes.isEmpty {
            results = results.filter {
                guard let cert = $0.certificationType else { return false }
                return filters.certificationTypes.contains(cert)
            }
        }

        return results
    }

    var favoriteRestaurants: [Restaurant] {
        allRestaurants.filter { favoriteIDs.contains($0.id) }
    }

    var activeFilterCount: Int {
        var count = 0
        if filters.halalStatuses.count < HalalStatus.allCases.count { count += 1 }
        if filters.hideAlcohol { count += 1 }
        if filters.hideSharedKitchen { count += 1 }
        if filters.cuisineType != nil { count += 1 }
        if !filters.certificationTypes.isEmpty { count += 1 }
        return count
    }

    func isFavorited(_ restaurant: Restaurant) -> Bool {
        favoriteIDs.contains(restaurant.id)
    }

    func load() async {
        isLoading = true
        errorMessage = nil
        do {
            allRestaurants = try await supabaseService.fetchRestaurants()
        } catch {
            allRestaurants = MockData.restaurants
        }
        isLoading = false
    }

    func loadFavorites(userID: UUID) async {
        do {
            let ids = try await supabaseService.fetchFavoriteIDs(userID: userID)
            favoriteIDs = Set(ids)
        } catch {
            // Silently fail — favorites not available offline
        }
    }

    func toggleFavorite(_ restaurant: Restaurant, userID: UUID) async {
        let wasFavorited = favoriteIDs.contains(restaurant.id)
        // Optimistic update
        if wasFavorited {
            favoriteIDs.remove(restaurant.id)
        } else {
            favoriteIDs.insert(restaurant.id)
        }
        do {
            if wasFavorited {
                try await supabaseService.removeFavorite(userID: userID, restaurantID: restaurant.id)
            } else {
                try await supabaseService.addFavorite(userID: userID, restaurantID: restaurant.id)
            }
        } catch {
            // Revert on failure
            if wasFavorited {
                favoriteIDs.insert(restaurant.id)
            } else {
                favoriteIDs.remove(restaurant.id)
            }
        }
    }

    func clearFavorites() {
        favoriteIDs = []
    }

    func submit(_ submission: Submission) async throws {
        try await supabaseService.submitHiddenHalal(submission)
    }

    func report(restaurant: Restaurant, reason: String) async throws {
        try await supabaseService.reportRestaurant(id: restaurant.id, reason: reason)
    }

    func resetFilters() {
        filters = FilterOptions()
    }
}
