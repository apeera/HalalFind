import SwiftUI

struct RestaurantRowView: View {
    let restaurant: Restaurant
    let distance: String?

    private var statusColor: Color { restaurant.halalStatus.color }

    private var initial: String {
        String(restaurant.name.first ?? "?").uppercased()
    }

    /// "Pakistani · $$ · 2301 W Devon Ave" — the street disambiguates chain branches.
    private var metaLine: String {
        [restaurant.cuisineType, restaurant.priceRange?.rawValue, restaurant.streetLine]
            .compactMap { $0 }
            .filter { !$0.isEmpty }
            .joined(separator: " · ")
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

                Text(metaLine)
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
                    .truncationMode(.tail)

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

                    if !restaurant.isOpenForBusiness {
                        // Only reachable from Saved — discovery surfaces filter closed out.
                        Text("·").foregroundStyle(.secondary).font(.caption)
                        Text("Permanently closed")
                            .font(.caption)
                            .fontWeight(.medium)
                            .foregroundStyle(.red)
                    } else if let hours = restaurant.hours {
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
