import SwiftUI

struct RestaurantListView: View {
    @Environment(RestaurantStore.self) private var store
    @Environment(LocationService.self) private var locationService
    @Binding var showFindMyMeal: Bool
    @Binding var showSubmit: Bool
    @Binding var showSurpriseMe: Bool

    private var sorted: [Restaurant] {
        let results = store.filteredRestaurants
        guard store.filters.sortOrder == .distance else { return results }
        guard locationService.userLocation != nil else { return results }
        return results.sorted { lhs, rhs in
            let distLhs = locationService.distance(to: lhs) ?? .greatestFiniteMagnitude
            let distRhs = locationService.distance(to: rhs) ?? .greatestFiniteMagnitude
            return distLhs < distRhs
        }
    }

    var body: some View {
        @Bindable var store = store
        Group {
            if store.isLoading {
                ProgressView("Loading restaurants...")
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if sorted.isEmpty {
                emptyState
            } else {
                ScrollView {
                    LazyVStack(spacing: 0, pinnedViews: [.sectionHeaders]) {
                        Section(header: quickFilterBar) {
                            // AI banner
                            Button { showFindMyMeal = true } label: {
                                HStack(spacing: 12) {
                                    Image(systemName: "wand.and.stars")
                                        .font(.system(size: 18))
                                        .foregroundStyle(.purple)
                                    Text("What are you in the mood for?")
                                        .font(.subheadline)
                                        .foregroundStyle(.secondary)
                                    Spacer()
                                    Image(systemName: "chevron.right")
                                        .font(.caption)
                                        .foregroundStyle(.secondary)
                                }
                                .padding(.horizontal, 16)
                                .padding(.vertical, 12)
                                .background(Color.purple.opacity(0.06), in: RoundedRectangle(cornerRadius: 12))
                                .padding(.horizontal, 16)
                                .padding(.top, 12)
                            }
                            .buttonStyle(PressScaleStyle())

                            summaryRow
                                .padding(.horizontal, 16)
                                .padding(.top, 8)
                                .padding(.bottom, 4)

                            ForEach(sorted) { restaurant in
                                NavigationLink(destination: RestaurantDetailView(restaurant: restaurant)) {
                                    RestaurantRowView(
                                        restaurant: restaurant,
                                        distance: locationService.formattedDistance(to: restaurant)
                                    )
                                    .padding(.horizontal, 16)
                                    .padding(.vertical, 12)
                                    .background(Color(.systemBackground))
                                }
                                .buttonStyle(PressScaleStyle())

                                Divider()
                                    .padding(.leading, 82)
                            }

                            Spacer(minLength: 24)
                        }
                    }
                }
                .background(Color(.systemGroupedBackground))
            }
        }
        .searchable(text: $store.searchText, prompt: "Search restaurants, cuisines...")
        .refreshable { await store.load() }
        .safeAreaInset(edge: .top, spacing: 0) {
            if store.usingFallbackData, let message = store.errorMessage {
                OfflineBanner(message: message) {
                    Task { await store.load() }
                }
            }
        }
        .overlay(alignment: .bottomTrailing) {
            SurpriseMeFAB { showSurpriseMe = true }
                .padding(.trailing, 16)
                .padding(.bottom, 16)
        }
    }

    // MARK: - Quick filter chip bar (independent toggles — combinable)

    private var quickFilterBar: some View {
        @Bindable var store = store
        let isAllActive = store.filters.halalStatuses == FilterOptions.defaultStatuses && !store.filters.hideAlcohol

        return ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                // All — resets to the default (verified-only) view
                QuickFilterChip(label: "All", isActive: isAllActive) {
                    store.filters.halalStatuses = FilterOptions.defaultStatuses
                    store.filters.hideAlcohol = false
                }

                // Fully Halal toggle (combinable with Hidden Halal)
                QuickFilterChip(label: "Fully Halal", isActive: isStatusActive(.fullyHalal)) {
                    toggleStatus(.fullyHalal)
                }

                // Hidden Halal toggle (same semantics as Fully — consistent)
                QuickFilterChip(label: "Hidden Halal", isActive: isStatusActive(.partialHalal)) {
                    toggleStatus(.partialHalal)
                }

                // No Alcohol toggle — independent, combinable with status filters
                QuickFilterChip(label: "No Alcohol", isActive: store.filters.hideAlcohol) {
                    store.filters.hideAlcohol.toggle()
                }
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 10)
        }
        .background(.regularMaterial)
        .overlay(alignment: .bottom) {
            Rectangle()
                .fill(Color(.separator).opacity(0.4))
                .frame(height: 0.5)
        }
    }

    // A status chip is "active" only when the user has narrowed away from the default.
    private func isStatusActive(_ status: HalalStatus) -> Bool {
        let all = FilterOptions.defaultStatuses
        return store.filters.halalStatuses != all && store.filters.halalStatuses.contains(status)
    }

    // Consistent toggle for every status chip: from the default → focus on one; otherwise
    // add/remove; never allow an empty selection (empty → back to the default).
    private func toggleStatus(_ status: HalalStatus) {
        let all = FilterOptions.defaultStatuses
        if store.filters.halalStatuses == all {
            store.filters.halalStatuses = [status]
        } else if store.filters.halalStatuses.contains(status) {
            store.filters.halalStatuses.remove(status)
            if store.filters.halalStatuses.isEmpty {
                store.filters.halalStatuses = all
            }
        } else {
            store.filters.halalStatuses.insert(status)
        }
    }

    // MARK: - Summary row

    private var summaryRow: some View {
        HStack {
            Text("\(sorted.count) restaurants")
                .font(.footnote)
                .foregroundStyle(.secondary)
            Spacer()
            HStack(spacing: 10) {
                let fullyCount = sorted.filter { $0.halalStatus == .fullyHalal }.count
                let partialCount = sorted.filter { $0.halalStatus == .partialHalal }.count
                if fullyCount > 0 {
                    HStack(spacing: 4) {
                        Circle().fill(.hfHalal).frame(width: 6, height: 6)
                        Text("\(fullyCount)").font(.footnote).foregroundStyle(.secondary)
                    }
                }
                if partialCount > 0 {
                    HStack(spacing: 4) {
                        Circle().fill(.hfHidden).frame(width: 6, height: 6)
                        Text("\(partialCount)").font(.footnote).foregroundStyle(.secondary)
                    }
                }
            }
        }
    }

    // MARK: - Empty state

    private var emptyState: some View {
        let isSearching = !store.searchText.isEmpty
        return ContentUnavailableView {
            Label {
                Text(isSearching ? "No results for \"\(store.searchText)\"" : "No restaurants found")
            } icon: {
                Image(systemName: isSearching ? "magnifyingglass" : "fork.knife.circle")
            }
        } description: {
            Text(isSearching
                 ? "Try a different name, cuisine, or neighborhood."
                 : "Try adjusting your filters.")
        } actions: {
            if !isSearching {
                Button("Clear Filters") { store.resetFilters() }
                    .buttonStyle(.bordered)
                    .tint(.hfHalal)
            }
            Button { showSubmit = true } label: {
                Label("Submit a spot", systemImage: "plus.circle.fill")
            }
            .buttonStyle(.borderedProminent)
            .tint(.hfHalal)
        }
    }
}

// MARK: - Quick filter chip

private struct QuickFilterChip: View {
    let label: String
    let isActive: Bool
    let action: () -> Void

    var body: some View {
        Button(action: {
            withAnimation(.spring(response: 0.25, dampingFraction: 0.75)) { action() }
        }, label: {
            Text(label)
                .font(.subheadline)
                .fontWeight(isActive ? .semibold : .regular)
                .foregroundStyle(isActive ? .white : Color(.label))
                .padding(.vertical, 7)
                .padding(.horizontal, 14)
                .background(Capsule().fill(isActive ? Color.green : Color(.secondarySystemGroupedBackground)))
        })
        .buttonStyle(.plain)
        .sensoryFeedback(.selection, trigger: isActive)
    }
}

// MARK: - Press scale button style (DoorDash pattern)

struct PressScaleStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .scaleEffect(configuration.isPressed ? 0.97 : 1)
            .animation(.spring(response: 0.2, dampingFraction: 0.7), value: configuration.isPressed)
    }
}

// MARK: - Offline / sample-data banner

/// Shown when the list is NOT live server data, so a stale or sample halal
/// verdict is never mistaken for a freshly-verified one.
struct OfflineBanner: View {
    let message: String
    let onRetry: () -> Void

    var body: some View {
        HStack(spacing: 10) {
            Image(systemName: "wifi.slash")
                .font(.footnote)
                .foregroundStyle(.hfHidden)
            Text(message)
                .font(.caption)
                .foregroundStyle(.primary)
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 8)
            Button("Retry", action: onRetry)
                .font(.caption.weight(.semibold))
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
