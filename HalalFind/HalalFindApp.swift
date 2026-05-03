import SwiftUI

@main
struct HalalFindApp: App {
    @State private var store = RestaurantStore()
    @State private var locationService = LocationService()
    @State private var auth = AuthService()
    @AppStorage("onboardingComplete") private var onboardingComplete = false

    var body: some Scene {
        WindowGroup {
            if onboardingComplete {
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
            } else {
                OnboardingView(isComplete: $onboardingComplete)
                    .environment(locationService)
            }
        }
    }
}
