import SwiftUI

struct RestaurantRowView: View {
    let restaurant: Restaurant
    let distance: String?

    private var statusColor: Color {
        switch restaurant.halalStatus {
        case .fullyHalal: .green
        case .partialHalal: .orange
        case .unverified: .gray
        }
    }

    var body: some View {
        HStack(spacing: 12) {
            ZStack {
                RoundedRectangle(cornerRadius: 10)
                    .fill(statusColor.opacity(0.12))
                    .frame(width: 44, height: 44)
                Text(restaurant.halalStatus.emoji)
                    .font(.title3)
            }

            VStack(alignment: .leading, spacing: 4) {
                Text(restaurant.name)
                    .font(.headline)
                    .lineLimit(1)

                HStack(spacing: 6) {
                    Text(restaurant.halalStatus.displayName)
                        .font(.caption)
                        .fontWeight(.semibold)
                        .foregroundStyle(statusColor)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(statusColor.opacity(0.1), in: Capsule())

                    if let cert = restaurant.certificationType {
                        Text(cert.displayName)
                            .font(.caption2)
                            .foregroundStyle(.secondary)
                    }
                }

                HStack(spacing: 8) {
                    if let cuisine = restaurant.cuisineType {
                        Text(cuisine)
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                    if restaurant.alcoholServed {
                        Label("Alcohol served", systemImage: "wineglass")
                            .font(.caption2)
                            .foregroundStyle(.orange)
                            .labelStyle(.iconOnly)
                    }
                }
            }

            Spacer()

            VStack(alignment: .trailing, spacing: 4) {
                if let distance {
                    Text(distance)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
                if let price = restaurant.priceRange {
                    Text(price.rawValue)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
            }
        }
        .padding(.vertical, 2)
    }
}
