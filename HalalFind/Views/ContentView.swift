import SwiftUI

struct ContentView: View {
    @Environment(RestaurantStore.self) private var store
    @Environment(SubscriptionService.self) private var subscriptions
    // Launch arg `-initialTab N` (NSArgumentDomain) selects the starting tab —
    // used by screenshot automation; defaults to 0 (Map) for real users.
    @State private var selectedTab = UserDefaults.standard.integer(forKey: "initialTab")
    @State private var showFilter = false
    @State private var showSubmit = false
    @State private var showFindMyMeal = false
    @State private var showHalalCheck = false
    @State private var showSurpriseMe = false

    var body: some View {
        TabView(selection: $selectedTab) {
            // Map — home. Carries the pinned "Is this place halal?" bar (the #1
            // job) and the Find My Meal + Surprise Me floating buttons.
            NavigationStack {
                MapContainerView(showHalalCheck: $showHalalCheck,
                                 showFindMyMeal: $showFindMyMeal,
                                 showSurpriseMe: $showSurpriseMe)
                    .navigationTitle("Bismillah Eats")
                    .navigationBarTitleDisplayMode(.inline)
                    .toolbar { discoverToolbar }
            }
            .tabItem { Label("Map", systemImage: "map.fill") }
            .tag(0)

            // List
            NavigationStack {
                RestaurantListView(
                    showFindMyMeal: $showFindMyMeal,
                    showSubmit: $showSubmit,
                    showSurpriseMe: $showSurpriseMe
                )
                .navigationTitle("Bismillah Eats")
                .navigationBarTitleDisplayMode(.inline)
                .toolbar { discoverToolbar }
                .toolbar {
                    ToolbarItem(placement: .navigationBarTrailing) {
                        Button { showHalalCheck = true } label: {
                            Image(systemName: "magnifyingglass.circle.fill")
                                .foregroundStyle(.hfHalal)
                        }
                        .accessibilityLabel("Check if a place is halal")
                    }
                }
            }
            .tabItem { Label("List", systemImage: "list.bullet") }
            .tag(1)

            // Saved — a first-class tab (was buried behind a toolbar heart).
            NavigationStack {
                SavedListView()
            }
            .tabItem { Label("Saved", systemImage: "heart.fill") }
            .tag(2)

            // Profile
            ProfileView()
                .tabItem { Label("Profile", systemImage: "person.circle.fill") }
                .tag(3)
        }
        .tint(.hfHalal)
        .sheet(isPresented: $showFilter) {
            FilterSheet()
                .presentationDetents([.medium, .large])
                .presentationDragIndicator(.visible)
        }
        .sheet(isPresented: $showSubmit) {
            SubmitView()
                .presentationDetents([.large])
                .presentationDragIndicator(.visible)
        }
        .sheet(isPresented: $showHalalCheck) {
            HalalCheckView(onSubmit: {
                showHalalCheck = false
                showSubmit = true
            })
            .environment(store)
            .presentationDetents([PresentationDetent.large])
            .presentationDragIndicator(.visible)
        }
        .sheet(isPresented: $showFindMyMeal) {
            FindMyMealView()
                .environment(store)
                .environment(subscriptions)
                .presentationDetents([.large])
                .presentationDragIndicator(.visible)
        }
        // Surprise Me — demoted from a whole tab to a moment: the floating
        // dice button on Map/List spins up a random pick.
        .sheet(isPresented: $showSurpriseMe) {
            SurpriseMeView()
                .environment(store)
        }
    }

    @ToolbarContentBuilder
    private var discoverToolbar: some ToolbarContent {
        ToolbarItem(placement: .navigationBarLeading) {
            Button { showSubmit = true } label: {
                Image(systemName: "plus.circle.fill")
                    .foregroundStyle(.hfHalal)
            }
            .accessibilityLabel("Add a restaurant")
        }
        ToolbarItem(placement: .navigationBarTrailing) {
            Button { showFilter = true } label: {
                ZStack(alignment: .topTrailing) {
                    Image(systemName: "slider.horizontal.3")
                    if store.activeFilterCount > 0 {
                        Circle()
                            .fill(.hfHalal)
                            .frame(width: 8, height: 8)
                            .offset(x: 4, y: -4)
                    }
                }
            }
            .accessibilityLabel("Filters")
            .accessibilityValue(store.activeFilterCount > 0 ? "\(store.activeFilterCount) active" : "None active")
        }
    }
}

// MARK: - Floating action buttons (shared by Map + List)

/// The two floating buttons above the tab bar. The big green sparkles button
/// opens Find My Meal — the headline AI feature — because sparkles is what
/// people read as "AI", and before 2026-10-12 it opened Surprise Me instead,
/// which confused users and left Find My Meal unreachable from the Map tab.
/// Surprise Me keeps a smaller dice button above it. Hidden on the map while
/// a card is open so they never collide.
struct DiscoverFABs: View {
    let findMeal: () -> Void
    let surprise: () -> Void

    var body: some View {
        VStack(spacing: 12) {
            Button(action: surprise) {
                Image(systemName: "dice.fill")
                    .font(.system(size: 18, weight: .semibold))
                    .foregroundStyle(.hfHalal)
                    .frame(width: 44, height: 44)
                    .background(.regularMaterial, in: Circle())
                    .shadow(color: .black.opacity(0.15), radius: 6, y: 3)
            }
            .accessibilityLabel("Surprise me — pick a random restaurant")

            Button(action: findMeal) {
                Image(systemName: "sparkles")
                    .font(.system(size: 22, weight: .semibold))
                    .foregroundStyle(.white)
                    .frame(width: 56, height: 56)
                    .background(.hfHalal, in: Circle())
                    .shadow(color: .black.opacity(0.25), radius: 8, y: 4)
            }
            .accessibilityLabel("Find My Meal — describe what you're craving")
        }
    }
}
