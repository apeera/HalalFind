import Foundation

// Seed data — split across MockData+Core.swift and MockData+Additional.swift
// to stay within SwiftLint file/body length limits.
enum MockData {
    static var restaurants: [Restaurant] { coreRestaurants + additionalRestaurants }

    // Must contain NO duplicates — these feed ForEach(id: \.self) in
    // FilterSheet and SubmitView, where duplicate ids are undefined behavior.
    static let cuisineTypes: [String] = [
        "Pakistani", "Indian", "Middle Eastern", "Lebanese",
        "Turkish", "Mediterranean", "American", "African", "Mexican", "Asian",
        "Malaysian", "Egyptian", "Thai", "Korean", "Pizza", "Bakery / Desserts",
        "Kurdish / Middle Eastern", "Middle Eastern / Gulf", "Middle Eastern / Cafe",
        "Mediterranean / Falafel", "Mexican / Halal", "Bakery / Middle Eastern",
        "Filipino", "Persian / Iranian", "Bosnian / Bakery", "Asian Fusion",
        "BBQ / American", "Latin / Steakhouse", "Middle Eastern / Fine Dining",
        "American / Gastropub", "Mediterranean / Cafe", "Mediterranean / Deli",
        "American / Burgers"
    ]
}
