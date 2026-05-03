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

struct FilterOptions: Equatable {
    var halalStatuses: Set<HalalStatus> = Set(HalalStatus.allCases)
    var hideAlcohol: Bool = false
    var hideSharedKitchen: Bool = false
    var cuisineType: String? = nil
    var certificationTypes: Set<CertificationType> = []

    var isDefault: Bool {
        halalStatuses == Set(HalalStatus.allCases) &&
        !hideAlcohol &&
        !hideSharedKitchen &&
        cuisineType == nil &&
        certificationTypes.isEmpty
    }
}
