import Foundation
import Combine

@Observable
@MainActor
final class RestaurantStore {
    var allRestaurants: [Restaurant] = []
    var favoriteIDs: Set<UUID> = []
    var isLoading = false
    var errorMessage: String?
    /// True when the list on screen is NOT live server data (offline cache or
    /// sample data). Views surface a banner so a stale/sample halal verdict is
    /// never presented as if it were freshly verified.
    var usingFallbackData = false
    var searchText = ""
    var filters = FilterOptions()

    private let supabaseService = SupabaseService.shared

    // Last-known-good fetch, persisted so an offline launch shows the real list
    // instead of frozen mock data.
    private var cacheURL: URL {
        let base = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask).first
            ?? FileManager.default.temporaryDirectory
        return base.appendingPathComponent("restaurants_cache.json")
    }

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

        if let cuisine = filters.cuisineType {
            results = results.filter { $0.cuisineType == cuisine }
        }

        if filters.sortOrder == .nameAZ {
            results.sort { $0.name < $1.name }
        }
        // .distance sort is handled in the view using LocationService

        return results
    }

    var favoriteRestaurants: [Restaurant] {
        allRestaurants.filter { favoriteIDs.contains($0.id) }
    }

    /// Cuisine options for the filter picker, derived from the loaded listings
    /// instead of a hardcoded list. The static `MockData.cuisineTypes` had drifted
    /// from the data: 2 of its options matched no restaurant at all (tapping them
    /// showed an empty screen, reading as a broken app) while 13 real cuisine
    /// values had no option and so were unreachable. Deriving it makes both
    /// failures structurally impossible — the filter can only ever offer cuisines
    /// that some visible restaurant actually has.
    var availableCuisines: [String] {
        Set(
            allRestaurants
                .compactMap(\.cuisineType)
                .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
                .filter { !$0.isEmpty }
        ).sorted()
    }

    var activeFilterCount: Int {
        var count = 0
        if filters.halalStatuses != FilterOptions.defaultStatuses { count += 1 }
        if filters.hideAlcohol { count += 1 }
        if filters.cuisineType != nil { count += 1 }
        if filters.sortOrder != .distance { count += 1 }
        return count
    }

    func isFavorited(_ restaurant: Restaurant) -> Bool {
        favoriteIDs.contains(restaurant.id)
    }

    func load() async {
        isLoading = true
        errorMessage = nil
        do {
            let fetched = try await supabaseService.fetchRestaurants()
            allRestaurants = fetched
            usingFallbackData = false
            cacheToDisk(fetched)
        } catch AppError.notConfigured {
            // Dev only: no Supabase configured → sample data, clearly labeled.
            allRestaurants = MockData.restaurants
            usingFallbackData = true
            errorMessage = "Showing sample data — live listings load once the app is connected."
        } catch {
            // Real fetch failure. Prefer the last good cache; fall back to sample
            // data only if there's no cache — and NEVER silently: usingFallbackData
            // drives an on-screen banner so a stale verdict is never mistaken for
            // a freshly-verified one.
            if let cached = loadFromDisk(), !cached.isEmpty {
                allRestaurants = cached
                errorMessage = "You're offline — showing your last saved list. Pull to refresh."
            } else {
                allRestaurants = MockData.restaurants
                errorMessage = "Couldn't reach the server — showing sample data. Pull to retry."
            }
            usingFallbackData = true
        }
        isLoading = false
    }

    private func cacheToDisk(_ restaurants: [Restaurant]) {
        guard let data = try? JSONEncoder().encode(restaurants) else { return }
        try? data.write(to: cacheURL, options: .atomic)
    }

    private func loadFromDisk() -> [Restaurant]? {
        guard let data = try? Data(contentsOf: cacheURL) else { return nil }
        return try? JSONDecoder().decode([Restaurant].self, from: data)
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

    func uploadEvidence(_ jpegData: Data) async throws -> String {
        try await supabaseService.uploadSubmissionEvidence(jpegData)
    }

    func report(restaurant: Restaurant, reason: String) async throws {
        try await supabaseService.reportRestaurant(id: restaurant.id, reason: reason)
    }

    func resetFilters() {
        filters = FilterOptions()
    }
}
