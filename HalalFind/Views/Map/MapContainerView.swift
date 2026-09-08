import SwiftUI
import MapKit

struct MapContainerView: View {
    @Environment(RestaurantStore.self) private var store
    @Environment(LocationService.self) private var locationService
    @Binding var showHalalCheck: Bool
    @Binding var showSurpriseMe: Bool
    @State private var selectedRestaurant: Restaurant?
    @State private var showLegend = false

    private static let initialSpan = MKCoordinateSpan(latitudeDelta: 0.15, longitudeDelta: 0.15)
    @State private var cameraPosition: MapCameraPosition = .region(
        MKCoordinateRegion(
            center: CLLocationCoordinate2D(latitude: 41.8781, longitude: -87.6298),
            span: initialSpan
        )
    )
    /// Visible span, tracked so clustering matches the current zoom.
    @State private var visibleSpan: MKCoordinateSpan = MapContainerView.initialSpan

    private var clusters: [MapCluster] {
        MapClustering.clusters(
            for: store.filteredRestaurants,
            span: visibleSpan,
            pinned: selectedRestaurant
        )
    }

    var body: some View {
        Map(position: $cameraPosition, selection: $selectedRestaurant) {
            ForEach(clusters) { cluster in
                if let restaurant = cluster.single {
                    Annotation(restaurant.name, coordinate: cluster.coordinate, anchor: .bottom) {
                        let isSelected = selectedRestaurant?.id == restaurant.id
                        RestaurantAnnotationView(restaurant: restaurant, isSelected: isSelected)
                            .onTapGesture { selectedRestaurant = restaurant }
                    }
                    .tag(restaurant)
                } else {
                    Annotation("", coordinate: cluster.coordinate) {
                        ClusterBubbleView(count: cluster.count)
                            .onTapGesture { zoomIn(on: cluster) }
                    }
                }
            }
            UserAnnotation()
        }
        .onMapCameraChange(frequency: .onEnd) { context in
            visibleSpan = context.region.span
        }
        // Hide Apple's own restaurant POI pins so they don't compete with our
        // verified green/orange status pins at city zoom.
        .mapStyle(.standard(pointsOfInterest: .excludingAll))
        .mapControls {
            MapCompass()
            MapUserLocationButton()
            MapScaleView()
        }
        .safeAreaInset(edge: .top, spacing: 0) {
            VStack(spacing: 0) {
                if store.usingFallbackData, let message = store.errorMessage {
                    OfflineBanner(message: message) {
                        Task { await store.load() }
                    }
                }
                if locationService.authorizationStatus == .denied {
                    LocationDeniedBanner()
                }
                // The #1 job — "is THIS place halal?" — pinned on the home
                // screen instead of hiding behind a toolbar icon.
                HalalCheckBar { showHalalCheck = true }
                    .padding(.horizontal, 16)
                    .padding(.top, 8)
                    .padding(.bottom, 4)
            }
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
                    .font(.system(size: 20))
                    .foregroundStyle(.secondary)
                    .frame(width: 44, height: 44)
                    .background(.regularMaterial, in: Circle())
                    .shadow(color: .black.opacity(0.1), radius: 4, y: 2)
            }
            .accessibilityLabel("What the colors mean")
            .padding(.trailing, 12)
            .padding(.top, 60)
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
        .overlay(alignment: .bottomTrailing) {
            // Surprise Me floating button — hidden while a card is up.
            if selectedRestaurant == nil {
                SurpriseMeFAB { showSurpriseMe = true }
                    .padding(.trailing, 16)
                    .padding(.bottom, 16)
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
    }

    /// Tap a cluster bubble → zoom toward it until its members separate.
    private func zoomIn(on cluster: MapCluster) {
        let newSpan = MKCoordinateSpan(
            latitudeDelta: max(visibleSpan.latitudeDelta / 3.2, MapClustering.minClusterSpan * 0.8),
            longitudeDelta: max(visibleSpan.longitudeDelta / 3.2, MapClustering.minClusterSpan * 0.8)
        )
        withAnimation(.hfSpring) {
            cameraPosition = .region(MKCoordinateRegion(center: cluster.coordinate, span: newSpan))
        }
    }
}

// MARK: - Pinned Halal Check bar (the promoted #1 job)

/// Looks like a search field, acts like a door: one tap opens the full
/// "Is this place halal?" lookup. Material so the map reads through it.
private struct HalalCheckBar: View {
    let onTap: () -> Void

    var body: some View {
        Button(action: onTap) {
            HStack(spacing: 8) {
                Image(systemName: "magnifyingglass")
                    .font(.subheadline)
                    .foregroundStyle(.hfHalal)
                Text("Is this place halal?")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                Spacer()
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 11)
            .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 12))
            .shadow(color: .black.opacity(0.08), radius: 6, y: 2)
        }
        .buttonStyle(.plain)
        .accessibilityLabel("Check if a place is halal")
        .accessibilityHint("Opens a search for any restaurant's halal status")
    }
}

// MARK: - Compact inline legend (always visible on the map)

private struct CompactLegend: View {
    let onTap: () -> Void

    var body: some View {
        Button(action: onTap) {
            HStack(spacing: 9) {
                // Only the verified statuses are shown by default (unverified is
                // opt-in). Mini pins use the same per-status glyph as the map so
                // the legend↔pin mapping survives colorblindness/grayscale.
                ForEach([HalalStatus.fullyHalal, .partialHalal], id: \.self) { status in
                    HStack(spacing: 4) {
                        ZStack {
                            Circle()
                                .fill(status.color)
                                .frame(width: 14, height: 14)
                            Image(systemName: status.pinSymbol)
                                .font(.system(size: 7, weight: .semibold))
                                .foregroundStyle(.white)
                        }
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
        .accessibilityLabel("Map legend: what the pin colors mean")
    }
}

// MARK: - Location denied banner

/// Shown when location permission is denied so the map doesn't silently sit on
/// downtown Chicago with no explanation. One tap opens the app's Settings page.
private struct LocationDeniedBanner: View {
    var body: some View {
        HStack(spacing: 10) {
            Image(systemName: "location.slash")
                .font(.footnote)
                .foregroundStyle(.secondary)
            Text("Location is off — showing Chicago")
                .font(.caption)
                .foregroundStyle(.primary)
            Spacer(minLength: 8)
            if let url = URL(string: UIApplication.openSettingsURLString) {
                Link("Enable", destination: url)
                    .font(.caption.weight(.semibold))
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(.regularMaterial)
        .overlay(alignment: .bottom) {
            Rectangle()
                .fill(Color(.separator).opacity(0.4))
                .frame(height: 0.5)
        }
    }
}

// MARK: - Halal Legend Sheet

struct HalalLegendView: View {
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            // ScrollView, not a bare VStack: on a detented sheet the fixed
            // stack extended under the nav bar, so the title drew on top of
            // this subtitle. Scroll content respects the bar (and survives
            // large Dynamic Type on small screens).
            ScrollView {
                VStack(alignment: .leading, spacing: 20) {
                    Text("Bismillah Eats uses three categories to help you eat with confidence.")
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                        .padding(.top, 4)

                    LegendRow(
                        status: .fullyHalal,
                        title: "Fully Halal",
                        description: """
                            The entire menu uses halal-certified or zabiha meat. \
                            All food is halal — though some locations may also serve alcohol. \
                            Use the 'No Alcohol' filter if that matters to you.
                            """
                    )

                    LegendRow(
                        status: .partialHalal,
                        title: "Hidden Halal",
                        description: """
                            A non-halal restaurant with specific halal dishes or halal-sourced cuts. \
                            The kitchen is not fully halal — confirm your dish with staff before ordering.
                            """
                    )

                    LegendRow(
                        status: .unverified,
                        title: "Unverified",
                        description: "Community-reported as potentially halal but not yet confirmed. Call ahead."
                    )

                    Divider()

                    Button {
                        dismiss()
                    } label: {
                        Label("Know a halal spot? Submit it", systemImage: "plus.circle.fill")
                            .font(.subheadline)
                            .foregroundStyle(.hfHalal)
                    }
                }
                .padding(24)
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
    let status: HalalStatus
    let title: String
    let description: String

    var body: some View {
        HStack(alignment: .top, spacing: 14) {
            ZStack {
                RoundedRectangle(cornerRadius: 10)
                    .fill(status.color.opacity(0.12))
                    .frame(width: 44, height: 44)
                StatusSeal(status: status, size: 28)
            }
            VStack(alignment: .leading, spacing: 4) {
                Text(title)
                    .font(.headline)
                    .foregroundStyle(status.color)
                Text(description)
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}
