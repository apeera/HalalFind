import SwiftUI

@main
struct HalalFindApp: App {
    @State private var store = RestaurantStore()
    @State private var locationService = LocationService()
    @State private var auth = AuthService()
    @State private var subscriptions = SubscriptionService()
    @AppStorage("onboardingComplete") private var onboardingComplete = false

    var body: some Scene {
        WindowGroup {
            if onboardingComplete {
                ContentView()
                    .environment(store)
                    .environment(locationService)
                    .environment(auth)
                    .environment(subscriptions)
                    .task {
                        locationService.requestPermission()
                        await store.load()
                        await auth.initialize()
                        subscriptions.configure()
                    }
                    .onChange(of: auth.currentUserID) { _, newID in
                        if let id = newID {
                            Task { await store.loadFavorites(userID: id) }
                            subscriptions.attachUser(userID: id.uuidString)
                        } else {
                            store.clearFavorites()
                            subscriptions.detachUser()
                        }
                    }
            } else {
                OnboardingView(isComplete: $onboardingComplete)
                    .environment(locationService)
            }
        }
    }
}
