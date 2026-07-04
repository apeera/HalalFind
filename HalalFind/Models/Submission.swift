import Foundation

struct Submission: Codable {
    var restaurantName: String
    var restaurantAddress: String
    var restaurantPhone: String
    var halalStatus: HalalStatus
    var cuisineType: String?
    var halalDishes: String
    var notes: String
    /// Optional evidence: a link (video/website/Maps) and/or an uploaded
    /// screenshot. Evidence is a LEAD for the review queue — a user saying
    /// "it's halal" is never a fact; the verifier + human review still gate.
    var evidenceURL: String
    var screenshotPath: String?

    enum CodingKeys: String, CodingKey {
        case restaurantName = "restaurant_name"
        case restaurantAddress = "restaurant_address"
        case restaurantPhone = "restaurant_phone"
        case halalStatus = "halal_status"
        case cuisineType = "cuisine_type"
        case halalDishes = "halal_dishes"
        case notes
        case evidenceURL = "evidence_url"
        case screenshotPath = "screenshot_path"
    }

    init() {
        restaurantName = ""
        restaurantAddress = ""
        restaurantPhone = ""
        halalStatus = .partialHalal

        halalDishes = ""
        notes = ""
        evidenceURL = ""
        screenshotPath = nil
    }

    // The DB CHECK requires evidence_url to be NULL or a real http(s) URL —
    // encode empty as NULL instead of "".
    func encode(to encoder: Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(restaurantName, forKey: .restaurantName)
        try container.encode(restaurantAddress, forKey: .restaurantAddress)
        try container.encode(restaurantPhone, forKey: .restaurantPhone)
        try container.encode(halalStatus, forKey: .halalStatus)
        try container.encodeIfPresent(cuisineType, forKey: .cuisineType)
        try container.encode(halalDishes, forKey: .halalDishes)
        try container.encode(notes, forKey: .notes)
        let trimmed = evidenceURL.trimmingCharacters(in: .whitespacesAndNewlines)
        try container.encodeIfPresent(trimmed.isEmpty ? nil : trimmed, forKey: .evidenceURL)
        try container.encodeIfPresent(screenshotPath, forKey: .screenshotPath)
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
