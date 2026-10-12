import SwiftUI

struct SurpriseMeView: View {
    @Environment(RestaurantStore.self) private var store
    @Environment(\.dismiss) private var dismiss
    @State private var picked: Restaurant?
    @State private var iconRotation: Double = 0
    @State private var cardScale: Double = 0.8
    @State private var cardOpacity: Double = 0

    private var pool: [Restaurant] { store.filteredRestaurants }

    var body: some View {
        NavigationStack {
            VStack(spacing: 28) {
                Spacer()
                sparkleIcon
                Group {
                    if pool.isEmpty {
                        emptyState
                    } else if let restaurant = picked {
                        restaurantCard(restaurant)
                            .scaleEffect(cardScale)
                            .opacity(cardOpacity)
                    }
                }
                Spacer()
                surpriseButton
            }
            .padding(.horizontal, 24)
            .padding(.bottom, 32)
            .navigationTitle("Surprise Me")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Done") { dismiss() }
                }
            }
            .onAppear { pick(animated: false) }
        }
    }

    private var sparkleIcon: some View {
        Image(systemName: "dice.fill")
            .font(.system(size: 72))
            .foregroundStyle(.hfHidden)
            .rotationEffect(.degrees(iconRotation))
            .animation(.spring(duration: 0.5), value: iconRotation)
    }

    private var emptyState: some View {
        VStack(spacing: 12) {
            Text("No restaurants match your current filters")
                .font(.headline)
                .multilineTextAlignment(.center)
            Text("Try adjusting your filters to get a suggestion")
                .font(.subheadline)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
        }
        .padding()
        .frame(height: 180)
    }

    private func restaurantCard(_ restaurant: Restaurant) -> some View {
        NavigationLink(destination: RestaurantDetailView(restaurant: restaurant)) {
            VStack(alignment: .leading, spacing: 14) {
                HStack(spacing: 12) {
                    ZStack {
                        RoundedRectangle(cornerRadius: 12)
                            .fill(statusColor(restaurant).opacity(0.13))
                            .frame(width: 52, height: 52)
                        Text(String(restaurant.name.first ?? "?").uppercased())
                            .font(.system(size: 22, weight: .semibold, design: .rounded))
                            .foregroundStyle(statusColor(restaurant))
                    }
                    VStack(alignment: .leading, spacing: 4) {
                        Text(restaurant.name)
                            .font(.title3)
                            .fontWeight(.bold)
                            .foregroundStyle(.primary)
                            .lineLimit(2)
                        HStack(spacing: 6) {
                            Circle()
                                .fill(statusColor(restaurant))
                                .frame(width: 7, height: 7)
                            Text(restaurant.halalStatus.displayName)
                                .font(.subheadline)
                                .fontWeight(.medium)
                                .foregroundStyle(statusColor(restaurant))
                        }
                    }
                    Spacer()
                    Image(systemName: "chevron.right")
                        .foregroundStyle(.secondary)
                }

                Divider()

                HStack(spacing: 16) {
                    if let cuisine = restaurant.cuisineType {
                        Label(cuisine, systemImage: "fork.knife")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                    if let price = restaurant.priceRange {
                        Text(price.rawValue)
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                    if restaurant.alcoholServed {
                        Label("Alcohol served", systemImage: "wineglass")
                            .font(.caption)
                            .foregroundStyle(.hfHidden)
                    }
                }

                Text(restaurant.address)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .lineLimit(2)

                if !restaurant.halalDishes.isEmpty {
                    Text("Halal dishes: " + restaurant.halalDishes.prefix(3).joined(separator: ", "))
                        .font(.caption)
                        .foregroundStyle(.hfHalal)
                        .lineLimit(2)
                }
            }
            .padding(20)
            .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 20))
        }
    }

    private var surpriseButton: some View {
        Button(action: { pick(animated: true) }) {
            Label(picked == nil ? "Surprise Me" : "Try Another", systemImage: "dice.fill")
                .font(.headline)
                .frame(maxWidth: .infinity)
                .frame(height: 52)
        }
        .buttonStyle(.borderedProminent)
        .tint(.hfHidden)
        .disabled(pool.isEmpty)
    }

    private func pick(animated: Bool) {
        guard !pool.isEmpty else { return }
        if animated {
            iconRotation += 360
            withAnimation(.easeIn(duration: 0.2)) {
                cardScale = 0.85
                cardOpacity = 0
            }
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) {
                picked = pool.randomElement()
                withAnimation(.spring(duration: 0.35)) {
                    cardScale = 1.0
                    cardOpacity = 1
                }
            }
        } else {
            picked = pool.randomElement()
            cardScale = 1.0
            cardOpacity = 1
        }
    }

    private func statusColor(_ restaurant: Restaurant) -> Color {
        switch restaurant.halalStatus {
        case .fullyHalal:   .hfHalal
        case .partialHalal: .hfHidden
        case .unverified:   .gray
        }
    }
}

#Preview {
    SurpriseMeView()
        .environment(RestaurantStore())
}
