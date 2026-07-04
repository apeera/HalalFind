import Foundation
import Supabase

// Represents a single AI-recommended restaurant pick
struct AIPick: Identifiable {
    let id: UUID
    let restaurant: Restaurant
    let reason: String
}

@Observable
@MainActor
final class AIService {
    var isLoading = false
    var errorMessage: String?

    // Returns top picks for the user's query from the provided restaurant list.
    // The Anthropic key lives server-side in the `find-meal` Edge Function — the
    // app never holds it. This method only sends a structured query + slim
    // restaurant list and gets back Claude's text response.
    func findMeals(query: String, restaurants: [Restaurant]) async -> [AIPick] {
        guard let client = SupabaseService.shared.client else {
            errorMessage = "AI search is unavailable right now."
            return []
        }
        guard !restaurants.isEmpty else {
            errorMessage = "No restaurants available to search."
            return []
        }

        isLoading = true
        errorMessage = nil
        defer { isLoading = false }

        let payload = MealRequest(
            query: query,
            restaurants: restaurants.prefix(150).map(SlimRestaurant.init)
        )

        do {
            let responseText = try await callFindMeal(client: client, payload: payload)
            let picks = parseResponse(responseText, restaurants: restaurants)
            if picks.isEmpty {
                errorMessage = "Couldn't find a match for that. Try describing something different."
            }
            return picks
        } catch {
            errorMessage = "Something went wrong. Please try again."
            return []
        }
    }

    // MARK: - Edge Function call

    private func callFindMeal(client: SupabaseClient, payload: MealRequest) async throws -> String {
        let response: MealResponse = try await client.functions.invoke(
            "find-meal",
            options: FunctionInvokeOptions(body: payload)
        )
        return response.text
    }

    // MARK: - Response parsing

    private func parseResponse(_ text: String, restaurants: [Restaurant]) -> [AIPick] {
        // Strip markdown code fences if Claude wraps the JSON
        var cleaned = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if cleaned.hasPrefix("```") {
            cleaned = cleaned
                .components(separatedBy: "\n")
                .dropFirst()
                .dropLast()
                .joined(separator: "\n")
        }

        guard
            let data = cleaned.data(using: .utf8),
            let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
            let picks = json["picks"] as? [[String: Any]]
        else { return [] }

        let restaurantByID: [UUID: Restaurant] = Dictionary(
            uniqueKeysWithValues: restaurants.compactMap { rest in (rest.id, rest) }
        )

        return picks.compactMap { pick -> AIPick? in
            guard
                let idString = pick["id"] as? String,
                let uuid = UUID(uuidString: idString),
                let restaurant = restaurantByID[uuid],
                let rawReason = pick["reason"] as? String
            else { return nil }
            return AIPick(id: uuid, restaurant: restaurant, reason: Self.sanitizeReason(rawReason))
        }
    }

    // Defense in depth against prompt injection: the Edge Function already
    // validates every id and caps/strips the reason, but we ALSO strip control/
    // bidi characters and cap length here before the reason is rendered next to
    // the (authoritative, DB-derived) status badge. The displayed halal status
    // never comes from this text — only from `restaurant.halalStatus`.
    // internal (not private) so the unit tests can exercise the sanitizer.
    static func sanitizeReason(_ raw: String) -> String {
        var out = ""
        for scalar in raw.unicodeScalars {
            let codePoint = scalar.value
            let banned = codePoint <= 0x1F || (0x7F...0x9F).contains(codePoint)
                || (0x200B...0x200F).contains(codePoint) || (0x202A...0x202E).contains(codePoint)
                || (0x2066...0x2069).contains(codePoint)
            out.unicodeScalars.append(banned ? " " : scalar)
        }
        let collapsed = out.split(separator: " ", omittingEmptySubsequences: true).joined(separator: " ")
        return String(collapsed.prefix(200))
    }
}

// MARK: - Edge Function payloads

private struct MealRequest: Encodable {
    let query: String
    let restaurants: [SlimRestaurant]
}

private struct SlimRestaurant: Encodable {
    let id: String
    let name: String
    let cuisine: String?
    let status: String
    let price: String?
    let alcohol: Bool
    let dishes: [String]

    init(_ restaurant: Restaurant) {
        id = restaurant.id.uuidString
        name = restaurant.name
        cuisine = restaurant.cuisineType
        status = restaurant.halalStatus.displayName
        price = restaurant.priceRange?.rawValue
        alcohol = restaurant.alcoholServed
        dishes = Array(restaurant.halalDishes.prefix(3))
    }
}

private struct MealResponse: Decodable {
    let text: String
}
