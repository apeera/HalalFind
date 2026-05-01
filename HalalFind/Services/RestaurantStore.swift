import Foundation
import Combine

@Observable
final class RestaurantStore {
    var allRestaurants: [Restaurant] = []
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

    var activeFilterCount: Int {
        var count = 0
        if filters.halalStatuses.count < HalalStatus.allCases.count { count += 1 }
        if filters.hideAlcohol { count += 1 }
        if filters.hideSharedKitchen { count += 1 }
        if filters.cuisineType != nil { count += 1 }
        if !filters.certificationTypes.isEmpty { count += 1 }
        return count
    }

    func load() async {
        isLoading = true
        errorMessage = nil
        do {
            allRestaurants = try await supabaseService.fetchRestaurants()
        } catch {
            // Fall back to mock data if Supabase not configured
            allRestaurants = MockData.restaurants
        }
        isLoading = false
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
