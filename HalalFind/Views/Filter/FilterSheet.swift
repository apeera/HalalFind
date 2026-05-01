import SwiftUI

struct FilterSheet: View {
    @Environment(RestaurantStore.self) private var store
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        @Bindable var store = store

        NavigationStack {
            Form {
                // Halal Status
                Section("Halal Status") {
                    ForEach(HalalStatus.allCases, id: \.self) { status in
                        HStack {
                            Text(status.emoji + "  " + status.displayName)
                            Spacer()
                            if store.filters.halalStatuses.contains(status) {
                                Image(systemName: "checkmark")
                                    .foregroundStyle(.green)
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

                // Dietary Preferences
                Section("Dietary Preferences") {
                    Toggle("Hide restaurants serving alcohol", isOn: $store.filters.hideAlcohol)
                        .tint(.green)
                    Toggle("Hide shared kitchen restaurants", isOn: $store.filters.hideSharedKitchen)
                        .tint(.green)
                }

                // Cuisine
                Section("Cuisine Type") {
                    Picker("Cuisine", selection: $store.filters.cuisineType) {
                        Text("Any").tag(Optional<String>.none)
                        ForEach(MockData.cuisineTypes, id: \.self) { cuisine in
                            Text(cuisine).tag(Optional(cuisine))
                        }
                    }
                }

                // Certification
                Section("Certification Type") {
                    ForEach(CertificationType.allCases, id: \.self) { cert in
                        HStack {
                            Text(cert.displayName)
                            Spacer()
                            if store.filters.certificationTypes.contains(cert) {
                                Image(systemName: "checkmark")
                                    .foregroundStyle(.green)
                                    .fontWeight(.semibold)
                            }
                        }
                        .contentShape(Rectangle())
                        .onTapGesture {
                            if store.filters.certificationTypes.contains(cert) {
                                store.filters.certificationTypes.remove(cert)
                            } else {
                                store.filters.certificationTypes.insert(cert)
                            }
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
            .navigationTitle("Filter")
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
