import SwiftUI

struct RestaurantRowView: View {
    let restaurant: Restaurant
    let distance: String?

    private var statusColor: Color { restaurant.halalStatus.color }

    private var initial: String {
        String(restaurant.name.first ?? "?").uppercased()
    }

    var body: some View {
        HStack(spacing: 14) {
            // Letter avatar with status color
            ZStack {
                RoundedRectangle(cornerRadius: HFMetrics.wellRadius)
                    .fill(statusColor.opacity(0.15))
                    .frame(width: HFMetrics.avatarWell, height: HFMetrics.avatarWell)
                Text(initial)
                    .font(.system(size: 22, weight: .semibold, design: .rounded))
                    .foregroundStyle(statusColor)
            }

            // Main content
            VStack(alignment: .leading, spacing: 4) {
                Text(restaurant.name)
                    .font(.hfDisplay(.headline))
                    .foregroundStyle(.primary)
                    .lineLimit(1)

                HStack(spacing: 6) {
                    if let cuisine = restaurant.cuisineType {
                        Text(cuisine)
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                    }
                    if let price = restaurant.priceRange, restaurant.cuisineType != nil {
                        Text("·").foregroundStyle(.secondary)
                        Text(price.rawValue)
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                    } else if let price = restaurant.priceRange {
                        Text(price.rawValue)
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                    }
                }

                HStack(spacing: 6) {
                    // Status dot + label
                    Circle()
                        .fill(statusColor)
                        .frame(width: 7, height: 7)
                    Text(restaurant.halalStatus.displayName)
                        .font(.caption)
                        .fontWeight(.medium)
                        .foregroundStyle(statusColor)

                    if restaurant.alcoholServed {
                        Text("·").foregroundStyle(.secondary).font(.caption)
                        Image(systemName: "wineglass")
                            .font(.caption2)
                            .foregroundStyle(.hfHidden)
                        Text("Alcohol")
                            .font(.caption)
                            .foregroundStyle(.hfHidden)
                    }
                }
            }

            Spacer(minLength: 0)

            // Distance
            if let distance {
                Text(distance)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.trailing)
            }
        }
        .padding(.vertical, 2)
    }
}
