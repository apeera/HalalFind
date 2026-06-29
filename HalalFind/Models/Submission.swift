import Foundation

struct Submission: Codable {
    var restaurantName: String
    var restaurantAddress: String
    var restaurantPhone: String
    var halalStatus: HalalStatus
    var cuisineType: String?
    var halalDishes: String
    var notes: String

    enum CodingKeys: String, CodingKey {
        case restaurantName = "restaurant_name"
        case restaurantAddress = "restaurant_address"
        case restaurantPhone = "restaurant_phone"
        case halalStatus = "halal_status"
        case cuisineType = "cuisine_type"
        case halalDishes = "halal_dishes"
        case notes
    }

    init() {
        restaurantName = ""
        restaurantAddress = ""
        restaurantPhone = ""
        halalStatus = .partialHalal

        halalDishes = ""
        notes = ""
    }
}

enum SortOrder: String, CaseIterable, Identifiable {
    case distance = "Nearest First"
    case nameAZ   = "A – Z"

    var id: String { rawValue }

    var icon: String {
        switch self {
        case .distance: "location.fill"
        case .nameAZ:   "textformat.abc"
        }
    }
}

struct FilterOptions: Equatable {
    /// Verified statuses shown by default. Unverified (call-list) spots are hidden
    /// unless the user explicitly enables them in the filter sheet — keeps the
    /// default map/list to confirmed halal only.
    static let defaultStatuses: Set<HalalStatus> = [.fullyHalal, .partialHalal]

    var halalStatuses: Set<HalalStatus> = FilterOptions.defaultStatuses
    var hideAlcohol: Bool = false
    var cuisineType: String?
    var sortOrder: SortOrder = .distance

    var isDefault: Bool {
        halalStatuses == FilterOptions.defaultStatuses &&
        !hideAlcohol &&
        cuisineType == nil &&
        sortOrder == .distance
    }
}
