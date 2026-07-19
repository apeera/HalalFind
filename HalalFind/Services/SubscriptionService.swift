import Foundation
import RevenueCat

@Observable
@MainActor
final class SubscriptionService {
    /// v1 LAUNCH MODE — subscriptions deferred until Premium has more than one
    /// feature. While true: RevenueCat is never configured (keeps the test key
    /// out of production), the paywall is unreachable, and Find My Meal is free
    /// for everyone behind the "Free during launch" tag. To ship Premium:
    /// flip to false, swap RevenueCatKeys to the appl_ production key, and wire
    /// the RC dashboard (CLAUDE.md §6). Every method below guards on this —
    /// Purchases.shared fatalErrors if touched before configure().
    static let launchFreeMode = true

    var isPremium = false
    var currentOffering: Offering?
    var isLoading = false
    var errorMessage: String?

    static let entitlementID = "premium"

    func configure() {
        guard !Self.launchFreeMode else { return }
        Purchases.logLevel = .warn
        Purchases.configure(withAPIKey: RevenueCatKeys.apiKey)
        Task { await refresh() }
    }

    func refresh() async {
        guard !Self.launchFreeMode else { return }
        isLoading = true
        do {
            let info = try await Purchases.shared.customerInfo()
            isPremium = info.entitlements[Self.entitlementID]?.isActive == true
            let offerings = try await Purchases.shared.offerings()
            currentOffering = offerings.current
        } catch {
            errorMessage = error.localizedDescription
        }
        isLoading = false
    }

    func purchase(_ package: Package) async throws {
        guard !Self.launchFreeMode else { return }
        let result = try await Purchases.shared.purchase(package: package)
        isPremium = result.customerInfo.entitlements[Self.entitlementID]?.isActive == true
    }

    func restore() async throws {
        guard !Self.launchFreeMode else { return }
        let info = try await Purchases.shared.restorePurchases()
        isPremium = info.entitlements[Self.entitlementID]?.isActive == true
    }

    func attachUser(userID: String) {
        guard !Self.launchFreeMode else { return }
        Task {
            _ = try? await Purchases.shared.logIn(userID)
        }
    }

    func detachUser() {
        guard !Self.launchFreeMode else { return }
        Task { _ = try? await Purchases.shared.logOut() }
    }
}
