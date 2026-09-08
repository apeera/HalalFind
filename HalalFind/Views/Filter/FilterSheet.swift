import SwiftUI

struct FilterSheet: View {
    @Environment(RestaurantStore.self) private var store
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        @Bindable var store = store

        NavigationStack {
            Form {
                // Sort
                Section("Sort By") {
                    ForEach(SortOrder.allCases) { order in
                        HStack(spacing: 12) {
                            Image(systemName: order.icon)
                                .foregroundStyle(.hfHalal)
                                .frame(width: 20)
                            Text(order.rawValue)
                            Spacer()
                            if store.filters.sortOrder == order {
                                Image(systemName: "checkmark")
                                    .foregroundStyle(.hfHalal)
                                    .fontWeight(.semibold)
                            }
                        }
                        .contentShape(Rectangle())
                        .onTapGesture { store.filters.sortOrder = order }
                    }
                }

                // Halal Status
                Section("Halal Status") {
                    ForEach(HalalStatus.allCases, id: \.self) { status in
                        HStack(spacing: 10) {
                            StatusSeal(status: status, size: 22)
                            Text(status.displayName)
                            Spacer()
                            if store.filters.halalStatuses.contains(status) {
                                Image(systemName: "checkmark")
                                    .foregroundStyle(.hfHalal)
                                    .fontWeight(.semibold)
                            }
                        }
                        .contentShape(Rectangle())
                        .onTapGesture {
                            if store.filters.halalStatuses.contains(status) {
                                if store.filters.halalStatuses.count > 1 {
                                    store.filters.halalStatuses.remove(status)
                                }
                            } else {
                                store.filters.halalStatuses.insert(status)
                            }
                        }
                    }
                }

                // Dietary
                Section("Dietary") {
                    Toggle("Alcohol-free only", isOn: $store.filters.hideAlcohol)
                        .tint(.hfHalal)
                }

                // Cuisine
                Section("Cuisine") {
                    Picker("Cuisine", selection: $store.filters.cuisineType) {
                        Text("Any").tag(Optional<String>.none)
                        // Live cuisines from the loaded listings — never a
                        // hardcoded list that misses (or invents) DB values.
                        ForEach(store.availableCuisines, id: \.self) { cuisine in
                            Text(cuisine).tag(Optional(cuisine))
                        }
                    }
                }

                if !store.filters.isDefault {
                    Section {
                        Button(role: .destructive) {
                            store.resetFilters()
                        } label: {
                            Label("Reset All Filters", systemImage: "arrow.counterclockwise")
                                .frame(maxWidth: .infinity, alignment: .center)
                        }
                    }
                }
            }
            .navigationTitle("Filter & Sort")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { dismiss() }
                        .fontWeight(.semibold)
                }
            }
        }
    }
}
