import SwiftUI
import RevenueCat

struct PaywallView: View {
    @Environment(SubscriptionService.self) private var subscriptions
    @Environment(\.dismiss) private var dismiss
    @State private var selectedPackage: Package?
    @State private var isPurchasing = false
    @State private var isRestoring = false
    @State private var errorMessage: String?

    // Only features that actually ship today. Do NOT list unbuilt features —
    // App Review purchases in sandbox and a "coming soon" screen is a rejection.
    private let features: [(icon: String, color: Color, title: String, detail: String)] = [
        ("wand.and.stars",       .purple, "Find My Meal (AI)",   "Describe your craving — get instant halal picks"),
        ("heart.text.square.fill", .hfHalal, "Support the mission", "Fund independent halal verification across Chicago"),
    ]

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 0) {
                    header
                    featureList
                    packagePicker
                    ctaSection
                }
            }
            .navigationTitle("")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Close") { dismiss() }
                }
            }
        }
        .task {
            await subscriptions.refresh()
            selectedPackage = subscriptions.currentOffering?.annual
                ?? subscriptions.currentOffering?.availablePackages.first
        }
    }

    // MARK: - Sections

    private var header: some View {
        VStack(spacing: 12) {
            Image(systemName: "fork.knife.circle.fill")
                .font(.system(size: 64))
                .foregroundStyle(.hfHalal)
                .padding(.top, 24)

            Text("HalalFind Premium")
                .font(.title2)
                .fontWeight(.bold)

            Text("Unlock Find My Meal and support the app")
                .font(.subheadline)
                .foregroundStyle(.secondary)
        }
        .padding(.bottom, 24)
    }

    private var featureList: some View {
        VStack(alignment: .leading, spacing: 16) {
            ForEach(features, id: \.title) { feature in
                HStack(spacing: 16) {
                    Image(systemName: feature.icon)
                        .foregroundStyle(feature.color)
                        .frame(width: 28)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(feature.title)
                            .font(.subheadline)
                            .fontWeight(.semibold)
                        Text(feature.detail)
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                }
            }
        }
        .padding(.horizontal, 28)
        .padding(.bottom, 28)
    }

    private var packagePicker: some View {
        Group {
            if subscriptions.isLoading {
                ProgressView().padding()
            } else if let offering = subscriptions.currentOffering {
                VStack(spacing: 10) {
                    ForEach(offering.availablePackages, id: \.identifier) { pkg in
                        PackageRow(package: pkg, isSelected: selectedPackage?.identifier == pkg.identifier) {
                            selectedPackage = pkg
                        }
                    }
                }
                .padding(.horizontal, 20)
                .padding(.bottom, 16)
            } else {
                Text("Pricing unavailable — check your connection")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .padding()
            }
        }
    }

    private var ctaSection: some View {
        VStack(spacing: 12) {
            if let error = errorMessage {
                Text(error)
                    .font(.caption)
                    .foregroundStyle(.red)
                    .multilineTextAlignment(.center)
            }

            Button {
                guard let pkg = selectedPackage else { return }
                Task { await buy(pkg) }
            } label: {
                Group {
                    if isPurchasing {
                        ProgressView()
                    } else {
                        Text(ctaLabel)
                            .fontWeight(.semibold)
                    }
                }
                .frame(maxWidth: .infinity)
                .frame(height: 52)
            }
            .buttonStyle(.borderedProminent)
            .tint(.hfHalal)
            .disabled(selectedPackage == nil || isPurchasing || isRestoring)

            Button {
                Task { await restore() }
            } label: {
                if isRestoring {
                    ProgressView()
                } else {
                    Text("Restore Purchases")
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                }
            }
            .disabled(isPurchasing || isRestoring)

            Text("Auto-renewable subscription. Payment is charged to your Apple ID and renews automatically unless canceled at least 24 hours before the period ends. Manage or cancel anytime in Settings.")
                .font(.caption2)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
                .padding(.horizontal, 24)

            if let privacyURL = URL(string: "https://www.notion.so/Privacy-Policy-HalalFind-35713a1844b480e3ad83f93f0f361dc9"),
               let termsURL = URL(string: "https://www.apple.com/legal/internet-services/itunes/dev/stdeula/") {
                HStack(spacing: 6) {
                    Link("Privacy Policy", destination: privacyURL)
                    Text("·").foregroundStyle(.secondary)
                    Link("Terms of Use", destination: termsURL)
                }
                .font(.caption2)
                .padding(.bottom, 32)
            }
        }
        .padding(.horizontal, 20)
    }

    private var ctaLabel: String {
        guard let pkg = selectedPackage else { return "Subscribe" }
        let intro = pkg.storeProduct.introductoryDiscount
        if let intro, intro.price == 0 {
            return "Start \(intro.subscriptionPeriod.periodTitle) Free Trial"
        }
        return "Subscribe — \(pkg.localizedPriceString)"
    }

    // MARK: - Actions

    private func buy(_ package: Package) async {
        isPurchasing = true
        errorMessage = nil
        do {
            try await subscriptions.purchase(package)
            if subscriptions.isPremium { dismiss() }
        } catch {
            errorMessage = error.localizedDescription
        }
        isPurchasing = false
    }

    private func restore() async {
        isRestoring = true
        errorMessage = nil
        do {
            try await subscriptions.restore()
            if subscriptions.isPremium { dismiss() }
        } catch {
            errorMessage = error.localizedDescription
        }
        isRestoring = false
    }
}

// MARK: - Package Row

private struct PackageRow: View {
    let package: Package
    let isSelected: Bool
    let onTap: () -> Void

    var body: some View {
        Button(action: onTap) {
            HStack {
                VStack(alignment: .leading, spacing: 2) {
                    Text(package.storeProduct.localizedTitle)
                        .font(.subheadline)
                        .fontWeight(.semibold)
                        .foregroundStyle(.primary)
                    Text(package.localizedPriceString + periodSuffix)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
                Spacer()
                if isSelected {
                    Image(systemName: "checkmark.circle.fill")
                        .foregroundStyle(.hfHalal)
                }
            }
            .padding(14)
            .background(
                RoundedRectangle(cornerRadius: 12)
                    .stroke(isSelected ? Color.green : Color(.systemGray4), lineWidth: isSelected ? 2 : 1)
            )
        }
    }

    private var periodSuffix: String {
        switch package.packageType {
        case .annual:   return " / year"
        case .monthly:  return " / month"
        case .weekly:   return " / week"
        default:        return ""
        }
    }
}

// MARK: - Helper

private extension SubscriptionPeriod {
    var periodTitle: String {
        switch unit {
        case .day:   return value == 7 ? "1-Week" : "\(value)-Day"
        case .week:  return "\(value)-Week"
        case .month: return "\(value)-Month"
        case .year:  return "\(value)-Year"
        @unknown default: return "Trial"
        }
    }
}

#Preview {
    PaywallView()
        .environment(SubscriptionService())
}
