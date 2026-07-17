import SwiftUI

/// A branded, shareable verdict card rendered off-screen via `ImageRenderer` and
/// dropped into the system share sheet. This is the virality loop: a forward into
/// a family group chat that reads as "HalalFind says THIS place is halal" —
/// verdict-first, on-brand, and colorblind-safe (seal glyph + status color).
///
/// HALAL GUARDRAIL: the verdict is always the largest element and never
/// overstates. For Hidden Halal the card never implies the whole place is halal —
/// it names the specific dishes and says "only some dishes." A generic-looking
/// card must never bury the green/orange verdict.
struct ShareCardView: View {
    let restaurant: Restaurant

    /// Fixed point size; the `ImageRenderer` scale bumps it to share resolution.
    static let cardSize = CGSize(width: 340, height: 440)

    private var status: HalalStatus { restaurant.halalStatus }

    var body: some View {
        VStack(spacing: 0) {
            verdictBand
            detailSection
        }
        .frame(width: Self.cardSize.width, height: Self.cardSize.height)
        .background(Color.white)
        .clipShape(RoundedRectangle(cornerRadius: 28))
        // Render deterministically regardless of the user's appearance setting.
        .environment(\.colorScheme, .light)
    }

    // MARK: - Verdict band (status color — the primary element)

    private var verdictBand: some View {
        VStack(spacing: 14) {
            StatusSeal(status: status, size: 78)
                .shadow(color: .black.opacity(0.18), radius: 10, y: 5)

            VStack(spacing: 4) {
                Text(status.displayName)
                    .font(.hfDisplay(.title, .bold))
                    .foregroundStyle(.white)
                Text(status.shortTagline)
                    .font(.subheadline.weight(.medium))
                    .foregroundStyle(.white.opacity(0.92))
                    .multilineTextAlignment(.center)
            }
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 34)
        .padding(.horizontal, 20)
        .background(status.color.gradient)
    }

    // MARK: - Detail section (name, place, dishes, brand)

    private var detailSection: some View {
        VStack(spacing: 12) {
            // Center the identity block so a dish-less Fully Halal card doesn't
            // leave a large empty gap; a dish-heavy Hidden Halal card just uses
            // the space instead.
            Spacer(minLength: 0)

            Text(restaurant.name)
                .font(.hfDisplay(.title2, .bold))
                .foregroundStyle(.black)
                .multilineTextAlignment(.center)
                .lineLimit(2)
                .minimumScaleFactor(0.7)

            if let meta = metaLine {
                Text(meta)
                    .font(.subheadline.weight(.medium))
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
            }

            HStack(spacing: 5) {
                Image(systemName: "mappin.circle.fill")
                    .font(.caption)
                    .foregroundStyle(status.color)
                Text(restaurant.address)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
            }

            // Hidden Halal: name the specific dishes so the card is useful AND
            // honest — it never reads as a whole-restaurant halal endorsement.
            if status == .partialHalal, !restaurant.halalDishes.isEmpty {
                dishesCallout
            }

            Spacer(minLength: 0)

            brandFooter
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
        .padding(20)
    }

    private var dishesCallout: some View {
        let items = restaurant.halalDishes.prefix(3).joined(separator: ", ")
        return VStack(spacing: 4) {
            Text("Order the halal dishes")
                .font(.caption.weight(.semibold))
                .foregroundStyle(status.color)
            Text(items)
                .font(.footnote)
                .foregroundStyle(.black)
                .multilineTextAlignment(.center)
        }
        .padding(12)
        .frame(maxWidth: .infinity)
        .background(status.color.opacity(0.12), in: RoundedRectangle(cornerRadius: 14))
    }

    private var brandFooter: some View {
        HStack(spacing: 6) {
            Image(systemName: "mappin.and.ellipse")
                .font(.footnote.weight(.bold))
                .foregroundStyle(status.color)
            Text("Bismillah Eats")
                .font(.hfDisplay(.subheadline, .bold))
                .foregroundStyle(.black)
            if let fresh = Freshness.label(restaurant.lastVerifiedDate) {
                Text("· \(fresh)")
                    .font(.caption2)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
            }
        }
    }

    private var metaLine: String? {
        var parts: [String] = []
        if let cuisine = restaurant.cuisineType { parts.append(cuisine) }
        if let price = restaurant.priceRange { parts.append(price.rawValue) }
        return parts.isEmpty ? nil : parts.joined(separator: " · ")
    }
}

// MARK: - Off-screen render

extension ShareCardView {
    /// Render the card to a share-ready SwiftUI `Image` off-screen. MainActor:
    /// `ImageRenderer` walks the view hierarchy. Returns nil if rendering fails,
    /// letting callers fall back to a plain-text share.
    @MainActor
    static func rendered(for restaurant: Restaurant) -> Image? {
        let renderer = ImageRenderer(content: ShareCardView(restaurant: restaurant))
        renderer.scale = 3
        guard let uiImage = renderer.uiImage else { return nil }
        return Image(uiImage: uiImage)
    }
}

#Preview {
    ShareCardView(restaurant: MockData.restaurants[1])
        .padding()
        .background(Color(.systemGroupedBackground))
}
