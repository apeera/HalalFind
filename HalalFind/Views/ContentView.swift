import SwiftUI

struct ContentView: View {
    @Environment(RestaurantStore.self) private var store
    @Environment(SubscriptionService.self) private var subscriptions
    @State private var selectedTab = 0
    @State private var showFilter = false
    @State private var showSubmit = false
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
                                    .foregroundStyle(.hfHalal)
                            }
                            .accessibilityLabel("Saved restaurants")
                        }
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

            // Surprise Me (free — a random pick from the current filters)
            NavigationStack {
                SurpriseMeView()
                    .environment(store)
            }
            .tabItem { Label("Surprise Me", systemImage: "sparkles") }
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
        .sheet(isPresented: $showSaved) {
            NavigationStack { SavedListView() }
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
