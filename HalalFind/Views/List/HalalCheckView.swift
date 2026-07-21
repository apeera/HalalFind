import SwiftUI

struct HalalCheckView: View {
    @Environment(RestaurantStore.self) private var store
    @Environment(\.dismiss) private var dismiss

    @State private var searchText = ""
    @FocusState private var isSearchFocused: Bool

    var onSubmit: () -> Void

    private var results: [Restaurant] {
        guard !searchText.isEmpty else { return [] }
        return store.allRestaurants.filter {
            $0.name.localizedCaseInsensitiveContains(searchText)
        }
    }

    var body: some View {
        NavigationStack {
            VStack(spacing: 0) {
                // Header
                VStack(spacing: 6) {
                    Text("Is this place halal?")
                        .font(.title2)
                        .fontWeight(.bold)
                    Text("Search any restaurant to check its status")
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                }
                .padding(.horizontal, 16)
                .padding(.top, 20)
                .padding(.bottom, 16)

                // Search field
                HStack(spacing: 8) {
                    Image(systemName: "magnifyingglass")
                        .foregroundStyle(.secondary)
                    TextField("Restaurant name…", text: $searchText)
                        .focused($isSearchFocused)
                        .submitLabel(.search)
                        .autocorrectionDisabled()

                    if !searchText.isEmpty {
                        Button {
                            withAnimation(.spring(response: 0.3, dampingFraction: 0.7)) {
                                searchText = ""
                            }
                        } label: {
                            Image(systemName: "xmark.circle.fill")
                                .foregroundStyle(.secondary)
                        }
                        .buttonStyle(.plain)
                    }
                }
                .padding(.horizontal, 12)
                .padding(.vertical, 10)
                .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 12))
                .padding(.horizontal, 16)
                .padding(.bottom, 12)

                Divider()

                // Results
                if searchText.isEmpty {
                    emptyPrompt
                } else if results.isEmpty {
                    noResults
                } else {
                    resultsList
                }
            }
            .background(Color(.systemGroupedBackground))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .navigationBarTrailing) {
                    Button("Done") { dismiss() }
                }
            }
            .onAppear {
                isSearchFocused = true
            }
        }
    }

    // MARK: - States

    private var emptyPrompt: some View {
        VStack(spacing: 16) {
            Spacer()
            Image(systemName: "fork.knife.circle")
                .font(.system(size: 52))
                .foregroundStyle(.secondary)
            Text("Type a restaurant name above")
                .font(.subheadline)
                .foregroundStyle(.secondary)
            Spacer()
        }
        .frame(maxWidth: .infinity)
    }

    private var noResults: some View {
        VStack(spacing: 20) {
            Spacer()
            Image(systemName: "questionmark.circle")
                .font(.system(size: 52))
                .foregroundStyle(.secondary)

            VStack(spacing: 6) {
                Text("Not in our database yet")
                    .font(.headline)
                Text("\"\(searchText)\" hasn't been added.")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
            }

            Button {
                dismiss()
                onSubmit()
            } label: {
                Label("Submit it →", systemImage: "plus.circle.fill")
                    .frame(maxWidth: .infinity)
            }
            .buttonStyle(.borderedProminent)
            .tint(.hfHalal)
            .padding(.horizontal, 48)

            Spacer()
        }
        .frame(maxWidth: .infinity)
        .padding(.horizontal, 16)
    }

    private var resultsList: some View {
        ScrollView {
            LazyVStack(spacing: 0) {
                ForEach(results) { restaurant in
                    NavigationLink(destination: RestaurantDetailView(restaurant: restaurant)) {
                        resultRow(restaurant)
                    }
                    .buttonStyle(PressScaleStyle())

                    Divider()
                        .padding(.leading, 16)
                }
            }
            .background(Color(.systemBackground))
            .clipShape(RoundedRectangle(cornerRadius: 12))
            .padding(.horizontal, 16)
            .padding(.top, 12)
        }
    }

    private func resultRow(_ restaurant: Restaurant) -> some View {
        let statusColor: Color = {
            switch restaurant.halalStatus {
            case .fullyHalal:   return .hfHalal
            case .partialHalal: return .hfHidden
            case .unverified:   return .gray
            }
        }()

        return HStack(spacing: 12) {
            // Icon well
            ZStack {
                RoundedRectangle(cornerRadius: 10)
                    .fill(statusColor.opacity(0.12))
                    .frame(width: 44, height: 44)
                StatusSeal(status: restaurant.halalStatus, size: 28)
            }

            VStack(alignment: .leading, spacing: 4) {
                Text(restaurant.name)
                    .font(.headline)
                    .foregroundStyle(.primary)
                    .lineLimit(1)

                // Street first so same-name branches (Zazas ×2) read as
                // distinct locations, not duplicate rows.
                Text(checkRowSubtitle(restaurant))
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
            }

            Spacer()

            // Status badge
            Text(restaurant.halalStatus.displayName)
                .font(.caption)
                .fontWeight(.semibold)
                .foregroundStyle(statusColor)
                .padding(.horizontal, 6)
                .padding(.vertical, 2)
                .background(statusColor.opacity(0.1), in: Capsule())

            Image(systemName: "chevron.right")
                .font(.caption)
                .foregroundStyle(.tertiary)
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 12)
        .background(Color(.systemBackground))
    }
}

// MARK: - Preview

#Preview {
    HalalCheckView(onSubmit: {})
        .environment(RestaurantStore())
}

// Street (before the first comma) + cuisine subtitle for check-sheet rows,
// so multi-branch chains read as distinct locations instead of duplicates.
private func checkRowSubtitle(_ r: Restaurant) -> String {
    let street = r.address
        .split(separator: ",", maxSplits: 1, omittingEmptySubsequences: true)
        .first.map { $0.trimmingCharacters(in: .whitespaces) } ?? r.address
    if let cuisine = r.cuisineType { return "\(street) · \(cuisine)" }
    return street
}
