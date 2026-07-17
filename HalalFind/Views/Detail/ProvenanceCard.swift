import SwiftUI

/// "How we verified this" — makes HalalFind's verification legible on every
/// listing. Nobody else in the category shows WHY or HOW RECENTLY a place was
/// checked; surfacing it is the difference between "a directory" and "the halal
/// app you trust." Consolidates method + freshness into one trust block.
struct ProvenanceCard: View {
    let restaurant: Restaurant

    // The strongest available verification signal, most-trusted first.
    private var method: (icon: String, text: String) {
        if let cert = restaurant.certificationType {
            return ("checkmark.seal.fill", cert.displayName)
        }
        if let label = restaurant.verifiedBy?.userFacingLabel {
            return ("checkmark.shield.fill", label)
        }
        if restaurant.confidenceScore < 0.8 {
            return ("person.2.fill", "Community-reported")
        }
        return ("checkmark.shield.fill", "Reviewed by Bismillah Eats")
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Label("How we verified this", systemImage: "checkmark.shield.fill")
                .font(.headline)
                .padding(.horizontal, 16)
                .padding(.top, 14)

            VStack(alignment: .leading, spacing: 10) {
                HStack(spacing: 10) {
                    Image(systemName: method.icon)
                        .foregroundStyle(.hfHalal)
                        .frame(width: 20)
                    Text(method.text)
                        .font(.subheadline)
                        .foregroundStyle(.primary)
                }

                if let label = Freshness.label(restaurant.lastVerifiedDate) {
                    HStack(spacing: 10) {
                        Image(systemName: "clock.badge.checkmark")
                            .foregroundStyle(Freshness.color(restaurant.lastVerifiedDate))
                            .frame(width: 20)
                        Text(label)
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                    }
                }

                if restaurant.confidenceScore < 0.8 {
                    Text("Community-reported — we recommend calling ahead to confirm.")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .padding(.horizontal, 16)
            .padding(.bottom, 14)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 16))
        .accessibilityElement(children: .combine)
    }
}

#Preview {
    ProvenanceCard(restaurant: MockData.restaurants[0])
        .padding()
        .background(Color(.systemGroupedBackground))
}
