import SwiftUI

struct RestaurantAnnotationView: View {
    let restaurant: Restaurant
    let isSelected: Bool

    private var color: Color {
        switch restaurant.halalStatus {
        case .fullyHalal: .green
        case .partialHalal: .orange
        case .unverified: .gray
        }
    }

    var body: some View {
        ZStack {
            Circle()
                .fill(color)
                .frame(width: isSelected ? 36 : 28, height: isSelected ? 36 : 28)
                .shadow(radius: isSelected ? 4 : 2)
            Image(systemName: "fork.knife")
                .font(.system(size: isSelected ? 16 : 12))
                .foregroundStyle(.white)
                .fontWeight(.semibold)
        }
        .animation(.spring(duration: 0.2), value: isSelected)
    }
}

struct RestaurantCardView: View {
    let restaurant: Restaurant
    let onDismiss: () -> Void
    @State private var showDetail = false

    var body: some View {
        NavigationLink(destination: RestaurantDetailView(restaurant: restaurant)) {
            HStack(spacing: 12) {
                ZStack {
                    RoundedRectangle(cornerRadius: 10)
                        .fill(statusColor.opacity(0.15))
                        .frame(width: 48, height: 48)
                    Text(restaurant.halalStatus.emoji)
                        .font(.title2)
                }

                VStack(alignment: .leading, spacing: 3) {
                    Text(restaurant.name)
                        .font(.headline)
                        .foregroundStyle(.primary)
                        .lineLimit(1)
                    Text(restaurant.halalStatus.displayName)
                        .font(.caption)
                        .foregroundStyle(statusColor)
                        .fontWeight(.semibold)
                    Text(restaurant.address)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                }

                Spacer()

                Image(systemName: "chevron.right")
                    .foregroundStyle(.secondary)
                    .font(.caption)
            }
            .padding(14)
            .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 16))
            .overlay(alignment: .topTrailing) {
                Button(action: onDismiss) {
                    Image(systemName: "xmark.circle.fill")
                        .foregroundStyle(.secondary)
                        .padding(6)
                }
            }
        }
    }

    private var statusColor: Color {
        switch restaurant.halalStatus {
        case .fullyHalal: .green
        case .partialHalal: .orange
        case .unverified: .gray
        }
    }
}
