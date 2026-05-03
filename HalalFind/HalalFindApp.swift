import SwiftUI

@main
struct HalalFindApp: App {
    @State private var store = RestaurantStore()
    @State private var locationService = LocationService()
    @State private var auth = AuthService()

    var body: some Scene {
        WindowGroup {
            ContentView()
                .environment(store)
                .environment(locationService)
                .environment(auth)
                .task {
                    locationService.requestPermission()
                    await store.load()
                    await auth.initialize()
                }
                .onChange(of: auth.currentUserID) { _, newID in
                    if let id = newID {
                        Task { await store.loadFavorites(userID: id) }
                    } else {
                        store.clearFavorites()
                    }
                }
        }
    }
}
