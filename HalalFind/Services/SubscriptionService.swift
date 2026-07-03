import Foundation
import RevenueCat

@Observable
@MainActor
final class SubscriptionService {
    var isPremium = false
    var currentOffering: Offering?
    var isLoading = false
    var errorMessage: String?

    static let entitlementID = "premium"

    func configure() {
        Purchases.logLevel = .warn
        Purchases.configure(withAPIKey: RevenueCatKeys.apiKey)
        Task { await refresh() }
    }

    func refresh() async {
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
        let result = try await Purchases.shared.purchase(package: package)
        isPremium = result.customerInfo.entitlements[Self.entitlementID]?.isActive == true
    }

    func restore() async throws {
        let info = try await Purchases.shared.restorePurchases()
        isPremium = info.entitlements[Self.entitlementID]?.isActive == true
    }

    func attachUser(userID: String) {
        Task {
            _ = try? await Purchases.shared.logIn(userID)
        }
    }

    func detachUser() {
        Task { _ = try? await Purchases.shared.logOut() }
    }
}
