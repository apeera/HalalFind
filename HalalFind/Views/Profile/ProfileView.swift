import SwiftUI

struct ProfileView: View {
    @Environment(AuthService.self) private var auth
    @Environment(SubscriptionService.self) private var subscriptions
    @State private var showPaywall = false
    @State private var showSignOutConfirm = false
    @State private var showDeleteConfirm = false
    @State private var isDeleting = false
    @State private var errorMessage: String?

    var body: some View {
        NavigationStack {
            switch auth.state {
            case .loading:
                ProgressView().navigationTitle("Profile")

            case .signedIn:
                signedInView.navigationTitle("Profile")

            case .signedOut, .guest:
                // No guest button here: the user is already browsing in this
                // tab, so "Continue as Guest" would be a no-op that looks broken.
                AuthSelectionView(showGuestOption: false)
                    .navigationTitle("")
                    .navigationBarTitleDisplayMode(.inline)
            }
        }
        .sheet(isPresented: $showPaywall) {
            PaywallView()
                .environment(subscriptions)
        }
    }

    private var signedInView: some View {
        List {
            // User header
            Section {
                HStack(spacing: 16) {
                    ZStack {
                        Circle()
                            .fill(.hfHalal.opacity(0.15))
                            .frame(width: 56, height: 56)
                        Text(avatarInitial)
                            .font(.title2)
                            .fontWeight(.semibold)
                            .foregroundStyle(.hfHalal)
                    }
                    VStack(alignment: .leading, spacing: 4) {
                        Text(auth.displayEmail ?? "Account")
                            .font(.headline)
                            .lineLimit(1)
                        if subscriptions.isPremium {
                            Label("Premium", systemImage: "star.fill")
                                .font(.caption)
                                .foregroundStyle(.yellow)
                        } else {
                            Text("Free Plan")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                    }
                }
                .padding(.vertical, 6)
            }

            // Premium upsell — hidden while subscriptions are deferred (launch mode)
            if !subscriptions.isPremium && !SubscriptionService.launchFreeMode {
                Section {
                    Button { showPaywall = true } label: {
                        HStack {
                            Image(systemName: "star.fill")
                                .foregroundStyle(.yellow)
                            VStack(alignment: .leading, spacing: 2) {
                                Text("Upgrade to Premium")
                                    .fontWeight(.semibold)
                                    .foregroundStyle(.primary)
                                Text("Find My Meal (AI) & support the app")
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            }
                            Spacer()
                            Image(systemName: "chevron.right")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                    }
                }
            }

            // Navigation
            Section {
                NavigationLink {
                    SavedListView()
                } label: {
                    Label("Saved Restaurants", systemImage: "heart.fill")
                        .foregroundStyle(.red)
                }
            }

            // Error
            if let error = errorMessage {
                Section {
                    Text(error).foregroundStyle(.red).font(.caption)
                }
            }

            // Sign out
            Section {
                Button(role: .destructive) {
                    showSignOutConfirm = true
                } label: {
                    Label("Sign Out", systemImage: "rectangle.portrait.and.arrow.right")
                }
            }

            // Delete account (App Store 5.1.1(v) — server-side, not just sign-out)
            Section {
                Button(role: .destructive) {
                    showDeleteConfirm = true
                } label: {
                    HStack {
                        Label("Delete Account", systemImage: "trash")
                        if isDeleting {
                            Spacer()
                            ProgressView()
                        }
                    }
                }
                .disabled(isDeleting)
            } footer: {
                Text("Permanently deletes your account and saved restaurants. This can't be undone.")
            }
        }
        .confirmationDialog(
            "Sign out of Bismillah Eats?",
            isPresented: $showSignOutConfirm,
            titleVisibility: .visible
        ) {
            Button("Sign Out", role: .destructive) {
                Task {
                    do {
                        try await auth.signOut()
                    } catch {
                        errorMessage = error.localizedDescription
                    }
                }
            }
        }
        .confirmationDialog(
            "Delete your account?",
            isPresented: $showDeleteConfirm,
            titleVisibility: .visible
        ) {
            Button("Delete Account", role: .destructive) {
                Task {
                    isDeleting = true
                    errorMessage = nil
                    do {
                        try await auth.deleteAccount()
                    } catch {
                        errorMessage = error.localizedDescription
                    }
                    isDeleting = false
                }
            }
        } message: {
            Text("This permanently deletes your account and all saved restaurants. This can't be undone.")
        }
    }

    private var avatarInitial: String {
        auth.displayEmail?.first.map(String.init) ?? "?"
    }
}

#Preview {
    ProfileView()
        .environment(AuthService())
        .environment(SubscriptionService())
}
