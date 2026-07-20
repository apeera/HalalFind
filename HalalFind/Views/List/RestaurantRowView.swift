import SwiftUI

struct RestaurantRowView: View {
    let restaurant: Restaurant
    let distance: String?

    private var statusColor: Color { restaurant.halalStatus.color }

    private var initial: String {
        String(restaurant.name.first ?? "?").uppercased()
    }

    // Street portion only (before the first comma) so multi-branch chains like
    // Bombay Eats read as distinct locations instead of duplicate listings.
    // Falls back to the full address when there's no comma.
    private var street: String {
        restaurant.address
            .split(separator: ",", maxSplits: 1, omittingEmptySubsequences: true)
            .first
            .map { $0.trimmingCharacters(in: .whitespaces) }
            ?? restaurant.address
    }

    var body: some View {
        HStack(spacing: 14) {
            // Photo thumbnail when we have one; letter avatar otherwise. The
            // photo is polish — status still reads from the dot + label below.
            ZStack {
                RoundedRectangle(cornerRadius: HFMetrics.wellRadius)
                    .fill(statusColor.opacity(0.15))
                    .frame(width: HFMetrics.avatarWell, height: HFMetrics.avatarWell)
                if let photo = restaurant.photoURL, let url = URL(string: photo) {
                    AsyncImage(url: url) { image in
                        image.resizable().scaledToFill()
                    } placeholder: {
                        Text(initial)
                            .font(.system(size: 22, weight: .semibold, design: .rounded))
                            .foregroundStyle(statusColor)
                    }
                    .frame(width: HFMetrics.avatarWell, height: HFMetrics.avatarWell)
                    .clipShape(RoundedRectangle(cornerRadius: HFMetrics.wellRadius))
                } else {
                    Text(initial)
                        .font(.system(size: 22, weight: .semibold, design: .rounded))
                        .foregroundStyle(statusColor)
                }
            }

            // Main content
            VStack(alignment: .leading, spacing: 4) {
                Text(restaurant.name)
                    .font(.hfDisplay(.headline))
                    .foregroundStyle(.primary)
                    .lineLimit(1)

                Text(street)
                    .font(.caption)
                    .foregroundStyle(.secondary)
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

                    if let hours = restaurant.hours {
                        Text("·").foregroundStyle(.secondary).font(.caption)
                        Text(hours.isOpen() ? "Open" : "Closed")
                            .font(.caption)
                            .fontWeight(.medium)
                            .foregroundStyle(hours.isOpen() ? .hfHalal : .secondary)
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
