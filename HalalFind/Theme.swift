import SwiftUI

// MARK: - Status color (single source of truth)
// Derive the green/orange/gray status color from the model everywhere, instead of
// re-declaring the same switch in each view (see Design System in CLAUDE.md).

extension HalalStatus {
    var color: Color {
        switch self {
        case .fullyHalal:   .green
        case .partialHalal: .orange
        case .unverified:   .gray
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

// MARK: - Motion (one spring, used everywhere)

extension Animation {
    /// Standard spring for state changes (favorite toggle, filter, selection).
    static let hfSpring = Animation.spring(response: 0.3, dampingFraction: 0.7)
}
