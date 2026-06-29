import SwiftUI
import MapKit

struct MapContainerView: View {
    @Environment(RestaurantStore.self) private var store
    @Environment(LocationService.self) private var locationService
    @State private var selectedRestaurant: Restaurant?
    @State private var showLegend = false
    @AppStorage("hasSeenHalalLegend") private var hasSeenLegend = false
    @State private var cameraPosition: MapCameraPosition = .region(
        MKCoordinateRegion(
            center: CLLocationCoordinate2D(latitude: 41.8781, longitude: -87.6298),
            span: MKCoordinateSpan(latitudeDelta: 0.15, longitudeDelta: 0.15)
        )
    )
    @State private var showZoomHint = false

    var body: some View {
        Map(position: $cameraPosition, selection: $selectedRestaurant) {
            ForEach(store.filteredRestaurants) { restaurant in
                Annotation(restaurant.name, coordinate: restaurant.coordinate, anchor: .bottom) {
                    let isSelected = selectedRestaurant?.id == restaurant.id
                    RestaurantAnnotationView(restaurant: restaurant, isSelected: isSelected)
                        .onTapGesture { selectedRestaurant = restaurant }
                }
                .tag(restaurant)
            }
            UserAnnotation()
        }
        .mapControls {
            MapCompass()
            MapUserLocationButton()
            MapScaleView()
        }
        .onChange(of: locationService.userLocation) { _, location in
            if let location {
                withAnimation {
                    cameraPosition = .region(MKCoordinateRegion(
                        center: location.coordinate,
                        span: MKCoordinateSpan(latitudeDelta: 0.08, longitudeDelta: 0.08)
                    ))
                }
            }
        }
        .overlay(alignment: .topTrailing) {
            Button { showLegend = true } label: {
                Image(systemName: "info.circle.fill")
                    .font(.system(size: 22))
                    .foregroundStyle(.white)
                    .shadow(radius: 3)
            }
            .padding(.trailing, 16)
            .padding(.top, 16)
        }
        .overlay(alignment: .top) {
            if showZoomHint {
                ZoomHintBanner()
                    .padding(.top, 16)
                    .transition(.opacity.combined(with: .move(edge: .top)))
            }
        }
        .overlay(alignment: .bottomLeading) {
            // Always-visible color key so first-time users understand the pins
            // immediately. Tap to open the full explainer. Hidden while a card is up.
            if selectedRestaurant == nil {
                CompactLegend { showLegend = true }
                    .padding(.leading, 12)
                    .padding(.bottom, 12)
                    .transition(.opacity)
            }
        }
        .overlay(alignment: .bottom) {
            if let restaurant = selectedRestaurant {
                RestaurantCardView(restaurant: restaurant) {
                    selectedRestaurant = nil
                }
                .padding()
                .transition(.move(edge: .bottom).combined(with: .opacity))
            }
        }
        .animation(.hfSpring, value: selectedRestaurant)
        .sheet(isPresented: $showLegend) {
            HalalLegendView()
                .presentationDetents([.medium])
                .presentationDragIndicator(.visible)
        }
        .onAppear {
            if !hasSeenLegend {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.8) {
                    showLegend = true
                    hasSeenLegend = true
                }
            }
            showZoomHintIfNeeded(count: store.filteredRestaurants.count)
        }
        .onChange(of: store.filteredRestaurants.count) { _, count in
            showZoomHintIfNeeded(count: count)
        }
    }

    private func showZoomHintIfNeeded(count: Int) {
        guard count >= 20 else { return }
        withAnimation(.easeInOut(duration: 0.3)) { showZoomHint = true }
        DispatchQueue.main.asyncAfter(deadline: .now() + 3) {
            withAnimation(.easeInOut(duration: 0.3)) { showZoomHint = false }
        }
    }
}

// MARK: - Compact inline legend (always visible on the map)

private struct CompactLegend: View {
    let onTap: () -> Void

    var body: some View {
        Button(action: onTap) {
            HStack(spacing: 9) {
                // Only the verified statuses are shown by default (unverified is opt-in)
                ForEach([HalalStatus.fullyHalal, .partialHalal], id: \.self) { status in
                    HStack(spacing: 4) {
                        Circle()
                            .fill(status.color)
                            .frame(width: 8, height: 8)
                        Text(status.displayName)
                            .font(.caption2)
                            .fontWeight(.medium)
                            .foregroundStyle(.primary)
                    }
                }
                Image(systemName: "info.circle")
                    .font(.caption2)
                    .foregroundStyle(.secondary)
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 8)
            .background(.regularMaterial, in: Capsule())
            .shadow(color: .black.opacity(0.1), radius: 6, y: 2)
        }
        .buttonStyle(.plain)
    }
}

// MARK: - Zoom Hint Banner

private struct ZoomHintBanner: View {
    var body: some View {
        Label("Zoom in to see all pins", systemImage: "minus.magnifyingglass")
            .font(.caption)
            .fontWeight(.medium)
            .foregroundStyle(.secondary)
            .padding(.horizontal, 12)
            .padding(.vertical, 8)
            .background(.regularMaterial, in: Capsule())
            .shadow(color: .black.opacity(0.08), radius: 8, y: 2)
    }
}

// MARK: - Halal Legend Sheet

struct HalalLegendView: View {
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            VStack(alignment: .leading, spacing: 0) {
                VStack(alignment: .leading, spacing: 20) {
                    Text("HalalFind uses three categories to help you eat with confidence.")
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                        .padding(.top, 4)

                    LegendRow(
                        color: .green,
                        emoji: "✅",
                        title: "Fully Halal",
                        description: """
                            The entire menu uses halal-certified or zabiha meat. \
                            All food is halal — though some locations may also serve alcohol. \
                            Use the 'No Alcohol' filter if that matters to you.
                            """
                    )

                    LegendRow(
                        color: .orange,
                        emoji: "🟡",
                        title: "Hidden Halal",
                        description: """
                            A non-halal restaurant with specific halal dishes or halal-sourced cuts. \
                            The kitchen is not fully halal — confirm your dish with staff before ordering.
                            """
                    )

                    LegendRow(
                        color: .gray,
                        emoji: "⚪️",
                        title: "Unverified",
                        description: "Community-reported as potentially halal but not yet confirmed. Call ahead."
                    )

                    Divider()

                    Button {
                        dismiss()
                    } label: {
                        Label("Know a halal spot? Submit it", systemImage: "plus.circle.fill")
                            .font(.subheadline)
                            .foregroundStyle(.green)
                    }
                }
                .padding(24)

                Spacer()
            }
            .navigationTitle("Understanding the Colors")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Got it") { dismiss() }
                        .fontWeight(.semibold)
                }
            }
        }
    }
}

private struct LegendRow: View {
    let color: Color
    let emoji: String
    let title: String
    let description: String

    var body: some View {
        HStack(alignment: .top, spacing: 14) {
            ZStack {
                RoundedRectangle(cornerRadius: 10)
                    .fill(color.opacity(0.12))
                    .frame(width: 44, height: 44)
                Text(emoji)
                    .font(.title3)
            }
            VStack(alignment: .leading, spacing: 4) {
                Text(title)
                    .font(.headline)
                    .foregroundStyle(color)
                Text(description)
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}
