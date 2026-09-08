import Foundation
import CoreLocation

struct Restaurant: Identifiable, Codable, Equatable, Hashable {
    let id: UUID
    var name: String
    var address: String

    /// Street portion of the address for compact rows, so same-name branches
    /// read as distinct locations. Prefix before the first comma; comma-less
    /// imports ("229 S Wabash Ave Chicago IL 60604") also get the trailing
    /// "IL <zip>" and "Chicago" stripped. Suburb names are kept — they help.
    var streetLine: String {
        var street = address
            .split(separator: ",", maxSplits: 1, omittingEmptySubsequences: true)
            .first.map(String.init) ?? address
        street = street.replacingOccurrences(
            of: #"\s+IL\s+\d{5}(-\d{4})?\s*$"#, with: "",
            options: [.regularExpression, .caseInsensitive])
        street = street.replacingOccurrences(
            of: #"\s+Chicago\s*$"#, with: "",
            options: [.regularExpression, .caseInsensitive])
        return street.trimmingCharacters(in: .whitespaces)
    }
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
    // Places backfill (2026-07): hours + one re-hosted hero photo. Photos are
    // credibility/polish only — they never carry or imply halal status.
    var hours: OpeningHours? = nil
    var photoURL: String? = nil
    var photoAttribution: String? = nil
    // Soft "permanently closed" flag set by scripts/refresh_places_details.py
    // (Google businessStatus). Optional so a DB without the column, an older
    // cache, or sample data all decode as open. Never changes halal status.
    var isClosed: Bool? = nil

    var coordinate: CLLocationCoordinate2D {
        CLLocationCoordinate2D(latitude: latitude, longitude: longitude)
    }

    /// Listings that should appear in discovery surfaces (list, map, roulette).
    /// Closed places stay in the store so Saved can still show them, labeled.
    var isOpenForBusiness: Bool { isClosed != true }

    static func openListings(_ restaurants: [Restaurant]) -> [Restaurant] {
        restaurants.filter(\.isOpenForBusiness)
    }

    /// Distinct cuisine labels present in a set of listings — what the filter
    /// picker offers, so it can never list a cuisine no row has (empty results)
    /// nor miss one the DB introduced. Values are whitespace-trimmed, empty and
    /// nil ones dropped, duplicates removed (the pickers use `ForEach(id: \.self)`,
    /// where duplicate ids are undefined behavior), and the result is sorted
    /// case-insensitively. Pure — no store/actor state, so it is unit-testable.
    static func cuisineTypes(in restaurants: [Restaurant]) -> [String] {
        var seen = Set<String>()
        var unique: [String] = []
        for restaurant in restaurants {
            let trimmed = (restaurant.cuisineType ?? "")
                .trimmingCharacters(in: .whitespacesAndNewlines)
            guard !trimmed.isEmpty, seen.insert(trimmed).inserted else { continue }
            unique.append(trimmed)
        }
        return unique.sorted { $0.localizedCaseInsensitiveCompare($1) == .orderedAscending }
    }

    static func == (lhs: Restaurant, rhs: Restaurant) -> Bool { lhs.id == rhs.id }
    func hash(into hasher: inout Hasher) { hasher.combine(id) }

    enum CodingKeys: String, CodingKey {
        case id, name, address, phone, latitude, longitude, website, notes, hours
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
        case photoURL = "photo_url"
        case photoAttribution = "photo_attribution"
        case isClosed = "is_closed"
    }
}

// MARK: - Opening hours (Google Places v1 `regularOpeningHours` shape, stored as JSONB)

struct OpeningHours: Codable, Equatable, Hashable {
    struct Period: Codable, Equatable, Hashable {
        struct Point: Codable, Equatable, Hashable {
            var day: Int      // 0 = Sunday … 6 = Saturday
            var hour: Int
            var minute: Int
        }
        var open: Point
        var close: Point?     // nil = open 24/7 in this period
    }

    var periods: [Period]
    var weekdayDescriptions: [String]

    // Google Places (New) is proto3 JSON: it omits zero-valued fields, so a Sunday
    // midnight point can arrive as {"hour": 9} with no `day`/`minute`. Decoding is
    // lenient (missing → 0) so one odd row can never break decoding of the whole
    // restaurants array (which would drop every user to cached/sample data).
    enum PointKeys: String, CodingKey { case day, hour, minute }

    /// Open right now? Computed live (a stored boolean would rot). Handles
    /// overnight spans (e.g. Fri 18:00 → Sat 02:00) by mapping every period
    /// onto absolute minutes within the week.
    func isOpen(at date: Date = Date(), calendar: Calendar = .current) -> Bool {
        guard !periods.isEmpty else { return false }
        let comp = calendar.dateComponents([.weekday, .hour, .minute], from: date)
        guard let weekday = comp.weekday, let hour = comp.hour, let minute = comp.minute else {
            return false
        }
        let week = 7 * 24 * 60
        let now = ((weekday - 1) * 24 * 60) + hour * 60 + minute  // weekday is 1-based (Sun=1)
        for period in periods {
            guard let close = period.close else { return true }   // 24/7
            let start = period.open.day * 24 * 60 + period.open.hour * 60 + period.open.minute
            var end = close.day * 24 * 60 + close.hour * 60 + close.minute
            if end <= start { end += week }                        // wraps past Saturday night
            for offset in [0, week] where (start..<end).contains(now + offset) {
                return true
            }
        }
        return false
    }

    /// Today's line from `weekdayDescriptions` (Google orders them Mon…Sun).
    func todayDescription(for date: Date = Date(), calendar: Calendar = .current) -> String? {
        guard weekdayDescriptions.count == 7,
              let weekday = calendar.dateComponents([.weekday], from: date).weekday else { return nil }
        let mondayFirst = (weekday + 5) % 7   // Sun(1)→6, Mon(2)→0 … Sat(7)→5
        return weekdayDescriptions[mondayFirst]
    }
}

extension OpeningHours.Period.Point {
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: OpeningHours.PointKeys.self)
        self.init(day: try c.decodeIfPresent(Int.self, forKey: .day) ?? 0,
                  hour: try c.decodeIfPresent(Int.self, forKey: .hour) ?? 0,
                  minute: try c.decodeIfPresent(Int.self, forKey: .minute) ?? 0)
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
