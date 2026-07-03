import SwiftUI

struct RestaurantAnnotationView: View {
    let restaurant: Restaurant
    let isSelected: Bool

    private var statusColor: Color { restaurant.halalStatus.color }

    var body: some View {
        VStack(spacing: 0) {
            ZStack {
                Circle()
                    .fill(statusColor)
                    .frame(width: isSelected ? 40 : 30, height: isSelected ? 40 : 30)
                    .shadow(color: statusColor.opacity(0.4), radius: isSelected ? 6 : 3, y: 2)

                // Per-status glyph (Theme.pinSymbol) — green vs orange hue alone
                // is indistinguishable to deuteranopic users; the shape carries
                // the verdict too.
                Image(systemName: restaurant.halalStatus.pinSymbol)
                    .font(.system(size: isSelected ? 16 : 11, weight: .semibold))
                    .foregroundStyle(.white)
            }

            // Pin tail
            Triangle()
                .fill(statusColor)
                .frame(width: isSelected ? 12 : 9, height: isSelected ? 8 : 6)
        }
        .animation(.hfSpring, value: isSelected)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("\(restaurant.name), \(restaurant.halalStatus.displayName)")
        .accessibilityAddTraits(.isButton)
    }
}

private struct Triangle: Shape {
    func path(in rect: CGRect) -> Path {
        var path = Path()
        path.move(to: CGPoint(x: rect.midX, y: rect.maxY))
        path.addLine(to: CGPoint(x: rect.minX, y: rect.minY))
        path.addLine(to: CGPoint(x: rect.maxX, y: rect.minY))
        path.closeSubpath()
        return path
    }
}

struct RestaurantCardView: View {
    let restaurant: Restaurant
    let onDismiss: () -> Void

    private var statusColor: Color { restaurant.halalStatus.color }

    var body: some View {
        NavigationLink(destination: RestaurantDetailView(restaurant: restaurant)) {
            HStack(spacing: 14) {
                ZStack {
                    RoundedRectangle(cornerRadius: HFMetrics.wellRadius)
                        .fill(statusColor.opacity(0.13))
                        .frame(width: HFMetrics.avatarWell, height: HFMetrics.avatarWell)
                    Text(restaurant.halalStatus.emoji)
                        .font(.title2)
                }

                VStack(alignment: .leading, spacing: 4) {
                    Text(restaurant.name)
                        .font(.hfDisplay(.headline))
                        .foregroundStyle(.primary)
                        .lineLimit(1)

                    HStack(spacing: 6) {
                        Text(restaurant.halalStatus.displayName)
                            .font(.caption)
                            .fontWeight(.semibold)
                            .foregroundStyle(statusColor)
                            .padding(.horizontal, 7)
                            .padding(.vertical, 3)
                            .background(statusColor.opacity(0.1), in: Capsule())

                        if let cuisine = restaurant.cuisineType {
                            Text(cuisine)
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                    }

                    Text(restaurant.address)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                }

                Spacer()

                Image(systemName: "chevron.right")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            .padding(16)
            .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 20))
            .shadow(color: .black.opacity(0.08), radius: 12, y: 4)
            .overlay(alignment: .topTrailing) {
                Button(action: onDismiss) {
                    Image(systemName: "xmark.circle.fill")
                        .font(.title3)
                        .foregroundStyle(.secondary)
                        .padding(10)
                }
                .accessibilityLabel("Close")
            }
        }
        .buttonStyle(.plain)
    }
}
