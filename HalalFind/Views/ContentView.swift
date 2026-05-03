import SwiftUI

struct ContentView: View {
    @Environment(RestaurantStore.self) private var store
    @State private var selectedTab = 0
    @State private var showFilter = false
    @State private var showSubmit = false

    var body: some View {
        TabView(selection: $selectedTab) {
            NavigationStack {
                MapContainerView()
                    .navigationTitle("HalalFind")
                    .navigationBarTitleDisplayMode(.inline)
                    .toolbar { discoverToolbar }
            }
            .tabItem { Label("Map", systemImage: "map.fill") }
            .tag(0)

            NavigationStack {
                RestaurantListView()
                    .navigationTitle("HalalFind")
                    .navigationBarTitleDisplayMode(.inline)
                    .toolbar { discoverToolbar }
            }
            .tabItem { Label("List", systemImage: "list.bullet") }
            .tag(1)

            NavigationStack {
                SavedListView()
            }
            .tabItem { Label("Saved", systemImage: "heart.fill") }
            .tag(2)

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
    }

    @ToolbarContentBuilder
    private var discoverToolbar: some ToolbarContent {
        ToolbarItem(placement: .navigationBarLeading) {
            Button {
                showSubmit = true
            } label: {
                Image(systemName: "plus.circle.fill")
                    .foregroundStyle(.green)
            }
        }
        ToolbarItem(placement: .navigationBarTrailing) {
            Button {
                showFilter = true
            } label: {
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
