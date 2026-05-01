import SwiftUI

@main
struct HalalFindApp: App {
    @State private var store = RestaurantStore()
    @State private var locationService = LocationService()

    var body: some Scene {
        WindowGroup {
            ContentView()
                .environment(store)
                .environment(locationService)
                .task {
                    locationService.requestPermission()
                    await store.load()
                }
        }
    }
}
