import Foundation

// Seed data — split across MockData+Core.swift and MockData+Additional.swift
// to stay within SwiftLint file/body length limits.
enum MockData {
    static var restaurants: [Restaurant] { coreRestaurants + additionalRestaurants }

    // SUBMISSION FORM ONLY — do NOT wire this back into FilterSheet. As a filter
    // source it silently drifted from the database: 2 entries here matched no
    // restaurant (tapping them showed an empty screen) while 13 real cuisine
    // values were missing, leaving those listings unfilterable. The filter now
    // derives its options from live data via `RestaurantStore.availableCuisines`.
    // Here the list is a curated set of suggestions for a NEW submission, so it
    // legitimately may contain cuisines no current restaurant has.
    //
    // Must contain NO duplicates — feeds ForEach(id: \.self) in SubmitView,
    // where duplicate ids are undefined behavior.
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
