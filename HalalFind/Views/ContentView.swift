import SwiftUI

struct ContentView: View {
    @Environment(RestaurantStore.self) private var store
    @Environment(SubscriptionService.self) private var subscriptions
    @State private var selectedTab = 0
    @State private var showFilter = false
    @State private var showSubmit = false
    @State private var showPaywall = false
    @State private var showSaved = false
    @State private var showFindMyMeal = false
    @State private var showHalalCheck = false

    var body: some View {
        TabView(selection: $selectedTab) {
            // Map
            NavigationStack {
                MapContainerView()
                    .navigationTitle("HalalFind")
                    .navigationBarTitleDisplayMode(.inline)
                    .toolbar { discoverToolbar }
            }
            .tabItem { Label("Map", systemImage: "map.fill") }
            .tag(0)

            // List
            NavigationStack {
                RestaurantListView(showFindMyMeal: $showFindMyMeal, showSubmit: $showSubmit)
                    .navigationTitle("HalalFind")
                    .navigationBarTitleDisplayMode(.inline)
                    .toolbar { discoverToolbar }
                    .toolbar {
                        ToolbarItem(placement: .navigationBarLeading) {
                            Button { showSaved = true } label: {
                                Image(systemName: "heart.fill")
                                    .foregroundStyle(.green)
                            }
                        }
                        ToolbarItem(placement: .navigationBarTrailing) {
                            Button { showHalalCheck = true } label: {
                                Image(systemName: "magnifyingglass.circle.fill")
                                    .foregroundStyle(.green)
                            }
                        }
                    }
            }
            .tabItem { Label("List", systemImage: "list.bullet") }
            .tag(1)

            // Surprise Me (premium)
            NavigationStack {
                if subscriptions.isPremium {
                    SurpriseMeView()
                        .environment(store)
                } else {
                    SurpriseMeLockedView { showPaywall = true }
                }
            }
            .tabItem { Label("Surprise Me", systemImage: "sparkles") }
            .tag(2)

            // Profile
            ProfileView()
                .tabItem { Label("Profile", systemImage: "person.circle.fill") }
                .tag(3)
        }
        .tint(.green)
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
        .sheet(isPresented: $showSaved) {
            NavigationStack { SavedListView() }
                .presentationDetents([.large])
                .presentationDragIndicator(.visible)
        }
        .sheet(isPresented: $showPaywall) {
            PaywallView()
                .environment(subscriptions)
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
    }

    @ToolbarContentBuilder
    private var discoverToolbar: some ToolbarContent {
        ToolbarItem(placement: .navigationBarLeading) {
            Button { showSubmit = true } label: {
                Image(systemName: "plus.circle.fill")
                    .foregroundStyle(.green)
            }
        }
        ToolbarItem(placement: .navigationBarTrailing) {
            Button { showFilter = true } label: {
                ZStack(alignment: .topTrailing) {
                    Image(systemName: "slider.horizontal.3")
                    if store.activeFilterCount > 0 {
                        Circle()
                            .fill(.green)
                            .frame(width: 8, height: 8)
                            .offset(x: 4, y: -4)
                    }
                }
            }
        }
    }
}

// MARK: - Surprise Me locked state

private struct SurpriseMeLockedView: View {
    let onUpgrade: () -> Void

    var body: some View {
        VStack(spacing: 24) {
            Spacer()
            Image(systemName: "sparkles")
                .font(.system(size: 72))
                .foregroundStyle(.orange)

            VStack(spacing: 8) {
                Text("Surprise Me")
                    .font(.title2)
                    .fontWeight(.bold)
                Text("Can't decide? Let HalalFind pick a restaurant for you — from your current filters.")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
                    .padding(.horizontal, 32)
            }

            Button(action: onUpgrade) {
                Label("Unlock with Premium", systemImage: "star.fill")
                    .fontWeight(.semibold)
                    .frame(maxWidth: .infinity)
                    .frame(height: 52)
            }
            .buttonStyle(.borderedProminent)
            .tint(.orange)
            .padding(.horizontal, 32)

            Spacer()
        }
        .navigationTitle("Surprise Me")
        .navigationBarTitleDisplayMode(.inline)
    }
}
