import SwiftUI

// MARK: - Brand colors (asset catalog, light/dark tuned)
// Evergreen reads "verified, trustworthy" (vs neon system green); saffron is
// food-grounded attention (vs alarm orange); warm stone reads intentional (vs
// disabled system gray). Dark variants are raised-luminance so wells/pins stay
// vivid on dark surfaces. Defined once here — never hardcode hex in views.

extension Color {
    static let hfHalal = Color("HFHalal")
    static let hfHidden = Color("HFHidden")
    static let hfUnverified = Color("HFUnverified")
}

// Enables implicit-member use in ShapeStyle positions: .fill(.hfHalal),
// .foregroundStyle(.hfHidden), .tint(.hfHalal) — same ergonomics as .hfHalal.
extension ShapeStyle where Self == Color {
    static var hfHalal: Color { .hfHalal }
    static var hfHidden: Color { .hfHidden }
    static var hfUnverified: Color { .hfUnverified }
}

// MARK: - Status color (single source of truth)
// Derive the status color from the model everywhere, instead of re-declaring
// the same switch in each view (see Design System in CLAUDE.md).

extension HalalStatus {
    var color: Color {
        switch self {
        case .fullyHalal:   .hfHalal
        case .partialHalal: .hfHidden
        case .unverified:   .hfUnverified
        }
    }

    /// One-line, action-oriented summary used on cards and the legend.
    var shortTagline: String {
        switch self {
        case .fullyHalal:   "All food is halal"
        case .partialHalal: "Only some dishes — order carefully"
        case .unverified:   "Not yet confirmed — call ahead"
        }
    }

    /// SF Symbol paired with the status color on map pins and legends.
    /// Status must NEVER be communicated by hue alone — green vs orange is the
    /// exact pair deuteranopic users confuse, so every pin carries a distinct
    /// glyph: checkmark = fully halal, fork = specific dishes, ? = unverified.
    var pinSymbol: String {
        switch self {
        case .fullyHalal:   "checkmark"
        case .partialHalal: "fork.knife"
        case .unverified:   "questionmark"
        }
    }
}

// MARK: - Freshness (the verification-recency cue — the visible anti-Zabihah edge)

/// How recently a listing was verified drives a color that cools with age.
/// Freshness is the moat made visible: "we know before Google does."
enum Freshness {
    static func color(_ date: Date?) -> Color {
        guard let days = daysSince(date) else { return .gray }
        switch days {
        case ..<14: return .hfHalal
        case ..<60: return .hfHidden
        default:    return .gray
        }
    }

    /// e.g. "Verified 12 days ago" / "Verified today". Nil when never verified.
    static func label(_ date: Date?) -> String? {
        guard let date else { return nil }
        return "Verified \(date.formatted(.relative(presentation: .named)))"
    }

    static func daysSince(_ date: Date?) -> Int? {
        guard let date else { return nil }
        return Calendar.current.dateComponents([.day], from: date, to: Date()).day
    }
}

// MARK: - Metrics (8pt grid — keep sizing consistent across views)

enum HFMetrics {
    /// Icon well in list rows and the map callout card.
    static let avatarWell: CGFloat = 52
    /// Smaller icon well used in the legend and compact rows.
    static let legendWell: CGFloat = 44
    /// Status emoji in the detail header (the one place a large emoji is warranted).
    static let statusEmoji: CGFloat = 44
    /// Standard corner radius for icon wells.
    static let wellRadius: CGFloat = 12
}

// MARK: - Status callout (reusable inline note: actionable orange / alcohol explainer)

struct StatusCallout: View {
    let icon: String
    let tint: Color
    let text: String

    var body: some View {
        HStack(alignment: .top, spacing: 8) {
            Image(systemName: icon)
                .font(.caption)
                .foregroundStyle(tint)
            Text(text)
                .font(.caption)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(tint.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
    }
}

// MARK: - Typography (rounded display voice)

extension Font {
    /// Display voice for names, the verdict label, distances, prices, big numbers.
    /// SF Pro Rounded reads warm and confident (the Beli/Apple-Fitness register)
    /// vs the default system look — native, Dynamic-Type safe, no custom fonts.
    /// Body/metadata keep the default SF Pro scale (see CLAUDE.md type scale).
    static func hfDisplay(_ style: Font.TextStyle, _ weight: Font.Weight = .semibold) -> Font {
        .system(style, design: .rounded).weight(weight)
    }
}

// MARK: - Motion (named springs, used everywhere)

extension Animation {
    /// Standard spring for state changes (filter, selection, toggle).
    static let hfSpring = Animation.spring(response: 0.3, dampingFraction: 0.7)
    /// Celebratory spring for moments worth a beat (favorite, verdict, roulette land).
    static let hfSpringPop = Animation.spring(response: 0.35, dampingFraction: 0.6)
}
