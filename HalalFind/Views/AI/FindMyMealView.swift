import SwiftUI

struct FindMyMealView: View {
    @Environment(RestaurantStore.self) private var store
    @Environment(SubscriptionService.self) private var subscriptions
    @Environment(AuthService.self) private var auth
    @Environment(\.dismiss) private var dismiss
    @State private var aiService = AIService()
    @State private var showPaywall = false
    @State private var showAuthPrompt = false
    @State private var query = ""
    @State private var picks: [AIPick] = []
    @State private var hasSearched = false
    @FocusState private var queryFocused: Bool

    // No proximity terms ("near me", "within N miles"): Find My Meal has no
    // location data yet, so promising distance would mislead. Location-aware
    // ranking is a v2 upgrade. Keep chips about cuisine/type/price/occasion.
    private let suggestions = [
        "Italian steakhouse",
        "Smash burgers",
        "Best biryani in the city",
        "Quick halal lunch under $$",
        "Shawarma, no alcohol",
        "A good family dinner spot"
    ]

    var body: some View {
        NavigationStack {
            Group {
                // Sign-in gate comes FIRST: the find-meal Edge Function rejects
                // anonymous callers (401) so our Claude key can't become an open
                // proxy. Without this, a guest would hit "Something went wrong"
                // on a feature we advertise as free.
                if !auth.isSignedIn {
                    signInContent
                } else if subscriptions.isPremium || SubscriptionService.launchFreeMode {
                    premiumContent
                } else {
                    lockedContent
                }
            }
            .background(Color(.systemGroupedBackground))
            .navigationTitle("Find My Meal")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Close") { dismiss() }
                }
            }
        }
        .sheet(isPresented: $showPaywall) {
            PaywallView()
                .environment(subscriptions)
        }
        .sheet(isPresented: $showAuthPrompt) {
            AuthPromptView(
                icon: "wand.and.stars",
                iconColor: .purple,
                title: "Sign in for Find My Meal",
                message: "Create a free account to use AI meal search. It keeps searches fair for everyone."
            )
            .environment(auth)
        }
    }

    // Shown to guests. Mirrors the favorites sign-in flow (FavoriteButton) so the
    // ask is consistent across the app.
    private var signInContent: some View {
        VStack(spacing: 24) {
            Spacer()
            Image(systemName: "wand.and.stars")
                .font(.system(size: 52))
                .foregroundStyle(.purple)
            VStack(spacing: 8) {
                Text("Find My Meal")
                    .font(.title2)
                    .fontWeight(.bold)
                Text("Describe what you're craving and AI will find the best halal matches for you.")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
                    .padding(.horizontal, 32)
                Text("Free during launch")
                    .font(.caption)
                    .fontWeight(.medium)
                    .foregroundStyle(.hfHalal)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 5)
                    .background(.hfHalal.opacity(0.1), in: Capsule())
                    .padding(.top, 4)
            }
            Button {
                showAuthPrompt = true
            } label: {
                Text("Sign in to continue")
                    .font(.headline)
                    .foregroundStyle(.white)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 16)
                    .background(Color.purple, in: RoundedRectangle(cornerRadius: 14))
            }
            .padding(.horizontal, 32)
            Text("A free account keeps AI searches fair for everyone.")
                .font(.caption)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
                .padding(.horizontal, 32)
            Spacer()
        }
    }

    private var premiumContent: some View {
        ScrollView {
            VStack(spacing: 24) {
                header
                if SubscriptionService.launchFreeMode {
                    Text("Free during launch")
                        .font(.caption)
                        .fontWeight(.medium)
                        .foregroundStyle(.hfHalal)
                        .padding(.horizontal, 10)
                        .padding(.vertical, 5)
                        .background(.hfHalal.opacity(0.1), in: Capsule())
                }
                inputSection
                if let error = aiService.errorMessage {
                    Text(error)
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                        .padding(.horizontal, 24)
                }
                if aiService.isLoading {
                    loadingState
                } else if hasSearched && !picks.isEmpty {
                    resultsSection
                } else if !hasSearched {
                    suggestionsSection
                }
                Spacer(minLength: 40)
            }
            .padding(.top, 8)
        }
    }

    private var lockedContent: some View {
        VStack(spacing: 24) {
            Spacer()
            Image(systemName: "wand.and.stars")
                .font(.system(size: 52))
                .foregroundStyle(.purple)
            VStack(spacing: 8) {
                Text("Find My Meal")
                    .font(.title2)
                    .fontWeight(.bold)
                Text("Describe what you're craving and AI will find the best halal matches for you.")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
                    .padding(.horizontal, 32)
            }
            Button {
                showPaywall = true
            } label: {
                Label("Unlock Premium", systemImage: "star.fill")
                    .font(.headline)
                    .foregroundStyle(.white)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 16)
                    .background(Color.purple, in: RoundedRectangle(cornerRadius: 14))
            }
            .padding(.horizontal, 32)
            Spacer()
        }
    }

    // MARK: - Header

    private var header: some View {
        VStack(spacing: 10) {
            Image(systemName: "wand.and.stars")
                .font(.system(size: 44))
                .foregroundStyle(.purple)

            Text("What are you in the mood for?")
                .font(.title3)
                .fontWeight(.bold)
                .multilineTextAlignment(.center)

            Text("Describe what you're craving and AI will find the best halal matches.")
                .font(.subheadline)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
                .padding(.horizontal, 32)
        }
        .padding(.top, 16)
    }

    // MARK: - Input

    private var inputSection: some View {
        VStack(spacing: 12) {
            HStack(spacing: 10) {
                TextField("e.g. spicy chicken, budget-friendly...", text: $query, axis: .vertical)
                    .lineLimit(2...4)
                    .focused($queryFocused)
                    .submitLabel(.search)
                    .onSubmit { search() }
                    .padding(14)
                    .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 14))

                Button(action: search) {
                    Group {
                        if aiService.isLoading {
                            ProgressView()
                                .tint(.white)
                        } else {
                            Image(systemName: "arrow.up")
                                .fontWeight(.semibold)
                        }
                    }
                    .frame(width: 48, height: 48)
                    .background(query.trimmingCharacters(in: .whitespaces).isEmpty ? Color.purple.opacity(0.4) : Color.purple,
                                in: RoundedRectangle(cornerRadius: 14))
                    .foregroundStyle(.white)
                }
                .disabled(query.trimmingCharacters(in: .whitespaces).isEmpty || aiService.isLoading)
            }
            .padding(.horizontal, 16)
        }
    }

    // MARK: - Loading

    private var loadingState: some View {
        VStack(spacing: 16) {
            ProgressView()
                .scaleEffect(1.2)
            Text("Finding your perfect match...")
                .font(.subheadline)
                .foregroundStyle(.secondary)
        }
        .frame(maxWidth: .infinity)
        .padding(.top, 32)
    }

    // MARK: - Results

    private var resultsSection: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("AI picks for you")
                .font(.headline)
                .padding(.horizontal, 16)

            ForEach(picks) { pick in
                NavigationLink(destination: RestaurantDetailView(restaurant: pick.restaurant)) {
                    AIPickCard(pick: pick)
                        .padding(.horizontal, 16)
                }
                .buttonStyle(PressScaleStyle())
            }

            Button {
                search()
            } label: {
                Label("Refresh picks", systemImage: "arrow.clockwise")
                    .font(.subheadline)
                    .foregroundStyle(.purple)
            }
            .padding(.top, 4)
            .frame(maxWidth: .infinity)
        }
    }

    // MARK: - Suggestions

    private var suggestionsSection: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Try asking...")
                .font(.subheadline)
                .foregroundStyle(.secondary)
                .padding(.horizontal, 16)

            FlowLayout(spacing: 8) {
                ForEach(suggestions, id: \.self) { suggestion in
                    Button {
                        query = suggestion
                        search()
                    } label: {
                        Text(suggestion)
                            .font(.subheadline)
                            .foregroundStyle(.purple)
                            .padding(.vertical, 8)
                            .padding(.horizontal, 14)
                            .background(Color.purple.opacity(0.08), in: Capsule())
                    }
                    .buttonStyle(.plain)
                }
            }
            .padding(.horizontal, 16)
        }
    }

    // MARK: - Action

    private func search() {
        let trimmed = query.trimmingCharacters(in: .whitespaces)
        guard !trimmed.isEmpty else { return }
        queryFocused = false
        hasSearched = true
        Task {
            // Never recommend a permanently-closed place (Saved may still hold one).
            picks = await aiService.findMeals(query: trimmed, restaurants: Restaurant.openListings(store.allRestaurants))
        }
    }
}

// MARK: - AI Pick Card

private struct AIPickCard: View {
    let pick: AIPick

    private var statusColor: Color {
        switch pick.restaurant.halalStatus {
        case .fullyHalal:   .hfHalal
        case .partialHalal: .hfHidden
        case .unverified:   .gray
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 12) {
                // Letter avatar
                ZStack {
                    RoundedRectangle(cornerRadius: 10)
                        .fill(statusColor.opacity(0.13))
                        .frame(width: 46, height: 46)
                    Text(String(pick.restaurant.name.first ?? "?").uppercased())
                        .font(.system(size: 20, weight: .semibold, design: .rounded))
                        .foregroundStyle(statusColor)
                }

                VStack(alignment: .leading, spacing: 3) {
                    Text(pick.restaurant.name)
                        .font(.headline)
                        .foregroundStyle(.primary)
                        .lineLimit(1)

                    HStack(spacing: 6) {
                        Circle().fill(statusColor).frame(width: 6, height: 6)
                        Text(pick.restaurant.halalStatus.displayName)
                            .font(.caption)
                            .fontWeight(.medium)
                            .foregroundStyle(statusColor)
                        if let cuisine = pick.restaurant.cuisineType {
                            Text("· \(cuisine)")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                        if let price = pick.restaurant.priceRange {
                            Text("· \(price.rawValue)")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                    }
                }

                Spacer()

                Image(systemName: "chevron.right")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }

            // AI reason
            HStack(spacing: 8) {
                Image(systemName: "sparkles")
                    .font(.caption)
                    .foregroundStyle(.purple)
                Text(pick.reason)
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(10)
            .background(Color.purple.opacity(0.06), in: RoundedRectangle(cornerRadius: 10))
        }
        .padding(16)
        .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 16))
    }
}

#Preview {
    FindMyMealView()
        .environment(RestaurantStore())
        .environment(SubscriptionService())
}
