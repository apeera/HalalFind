import Foundation
import Supabase

final class SupabaseService {
    static let shared = SupabaseService()

    private var client: SupabaseClient? {
        let url = Config.supabaseURL
        let key = Config.supabaseAnonKey
        guard !url.isEmpty, !key.isEmpty,
              let supabaseURL = URL(string: url) else { return nil }
        return SupabaseClient(supabaseURL: supabaseURL, supabaseKey: key)
    }

    func fetchRestaurants() async throws -> [Restaurant] {
        guard let client else { throw AppError.notConfigured }
        return try await client
            .from("restaurants")
            .select()
            .order("name")
            .execute()
            .value
    }

    func fetchRestaurantsNear(lat: Double, lng: Double, radiusMeters: Double = 10000) async throws -> [Restaurant] {
        guard let client else { throw AppError.notConfigured }
        return try await client
            .rpc("restaurants_near", params: [
                "lat": lat,
                "lng": lng,
                "radius_meters": radiusMeters
            ])
            .execute()
            .value
    }

    func submitHiddenHalal(_ submission: Submission) async throws {
        guard let client else { throw AppError.notConfigured }
        try await client
            .from("submissions")
            .insert(submission)
            .execute()
    }

    func reportRestaurant(id: UUID, reason: String) async throws {
        guard let client else { throw AppError.notConfigured }
        try await client
            .from("reports")
            .insert(["restaurant_id": id.uuidString, "reason": reason])
            .execute()
    }
}

enum AppError: LocalizedError {
    case notConfigured

    var errorDescription: String? {
        switch self {
        case .notConfigured:
            "Supabase not configured. Using local data."
        }
    }
}
