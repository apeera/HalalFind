import Foundation
import CoreLocation

struct Restaurant: Identifiable, Codable, Equatable, Hashable {
    let id: UUID
    var name: String
    var address: String
    var phone: String?
    var latitude: Double
    var longitude: Double
    var halalStatus: HalalStatus
    var certificationType: CertificationType?
    var alcoholServed: Bool
    var sharedKitchen: Bool
    var halalDishes: [String]
    var cuisineType: String?
    var priceRange: PriceRange?
    var verifiedBy: VerificationSource?
    var confidenceScore: Double
    var website: String?
    var notes: String?
    var reportCount: Int
    var lastVerifiedDate: Date?

    var coordinate: CLLocationCoordinate2D {
        CLLocationCoordinate2D(latitude: latitude, longitude: longitude)
    }

    static func == (lhs: Restaurant, rhs: Restaurant) -> Bool { lhs.id == rhs.id }
    func hash(into hasher: inout Hasher) { hasher.combine(id) }

    enum CodingKeys: String, CodingKey {
        case id, name, address, phone, latitude, longitude, website, notes
        case halalStatus = "halal_status"
        case certificationType = "certification_type"
        case alcoholServed = "alcohol_served"
        case sharedKitchen = "shared_kitchen"
        case halalDishes = "halal_dishes"
        case cuisineType = "cuisine_type"
        case priceRange = "price_range"
        case verifiedBy = "verified_by"
        case confidenceScore = "confidence_score"
        case reportCount = "report_count"
        case lastVerifiedDate = "last_verified_date"
    }
}

enum HalalStatus: String, Codable, CaseIterable {
    case fullyHalal = "fully_halal"
    case partialHalal = "partial_halal"
    case unverified = "unverified"

    var displayName: String {
        switch self {
        case .fullyHalal: "Fully Halal"
        case .partialHalal: "Hidden Halal"
        case .unverified: "Unverified"
        }
    }

    var emoji: String {
        switch self {
        case .fullyHalal: "✅"
        case .partialHalal: "🟡"
        case .unverified: "❓"
        }
    }
}

enum CertificationType: String, Codable, CaseIterable {
    case zabiha
    case certified
    case ownerClaimed = "owner_claimed"
    case aiVerified = "ai_verified"
    case communityVerified = "community_verified"

    var displayName: String {
        switch self {
        case .zabiha: "Zabiha"
        case .certified: "Certified Halal"
        case .ownerClaimed: "Owner Claimed"
        case .aiVerified: "AI Verified"
        case .communityVerified: "Community Verified"
        }
    }
}

enum PriceRange: String, Codable, CaseIterable {
    case budget = "$"
    case moderate = "$$"
    case upscale = "$$$"
    case fine = "$$$$"
}

enum VerificationSource: String, Codable {
    case aiCall = "ai_call"
    case community
    case owner
    case manual

    var userFacingLabel: String? {
        switch self {
        case .aiCall:    "AI Verified"
        case .owner:     "Owner Verified"
        case .manual:    "Staff Verified"
        case .community: nil  // internal signal — not shown to users
        }
    }
}
