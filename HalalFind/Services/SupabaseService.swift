import Foundation
import Supabase

final class SupabaseService {
    static let shared = SupabaseService()

    let client: SupabaseClient?

    private init() {
        let url = Config.supabaseURL
        let key = Config.supabaseAnonKey
        guard !url.isEmpty, !key.isEmpty, let supabaseURL = URL(string: url) else {
            client = nil
            return
        }
        client = SupabaseClient(supabaseURL: supabaseURL, supabaseKey: key)
    }

    var isConfigured: Bool { client != nil }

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
            .rpc("restaurants_near", params: ["lat": lat, "lng": lng, "radius_meters": radiusMeters])
            .execute()
            .value
    }

    func submitHiddenHalal(_ submission: Submission) async throws {
        guard let client else { throw AppError.notConfigured }
        try await client.from("submissions").insert(submission).execute()
    }

    /// Upload a submission screenshot to the PRIVATE evidence bucket.
    /// Requires a signed-in user — the storage policy only allows writes under
    /// the caller's own `uid/` prefix, and nobody but the review pipeline
    /// (service role) can read the bucket. Returns the stored path.
    func uploadSubmissionEvidence(_ jpegData: Data) async throws -> String {
        guard let client else { throw AppError.notConfigured }
        guard let userID = client.auth.currentSession?.user.id else {
            throw AppError.notConfigured
        }
        let path = "\(userID.uuidString.lowercased())/\(UUID().uuidString).jpg"
        try await client.storage
            .from("submission-evidence")
            .upload(path, data: jpegData, options: FileOptions(contentType: "image/jpeg"))
        return path
    }

    func reportRestaurant(id: UUID, reason: String) async throws {
        guard let client else { throw AppError.notConfigured }
        try await client
            .from("reports")
            .insert(["restaurant_id": id.uuidString, "reason": reason])
            .execute()
    }

    // MARK: - Favorites

    func fetchFavoriteIDs(userID: UUID) async throws -> [UUID] {
        guard let client else { throw AppError.notConfigured }
        let records: [FavoriteRecord] = try await client
            .from("user_favorites")
            .select("restaurant_id")
            .eq("user_id", value: userID)
            .execute()
            .value
        return records.map { $0.restaurantID }
    }

    func addFavorite(userID: UUID, restaurantID: UUID) async throws {
        guard let client else { throw AppError.notConfigured }
        try await client
            .from("user_favorites")
            .insert(FavoriteInsert(userID: userID, restaurantID: restaurantID))
            .execute()
    }

    func removeFavorite(userID: UUID, restaurantID: UUID) async throws {
        guard let client else { throw AppError.notConfigured }
        try await client
            .from("user_favorites")
            .delete()
            .eq("user_id", value: userID)
            .eq("restaurant_id", value: restaurantID)
            .execute()
    }
}

enum AppError: LocalizedError {
    case notConfigured

    var errorDescription: String? {
        "Supabase not configured. Using local data."
    }
}

private struct FavoriteRecord: Decodable {
    let restaurantID: UUID
    enum CodingKeys: String, CodingKey { case restaurantID = "restaurant_id" }
}

private struct FavoriteInsert: Encodable {
    let userID: UUID
    let restaurantID: UUID
    enum CodingKeys: String, CodingKey {
        case userID = "user_id"
        case restaurantID = "restaurant_id"
    }
}
