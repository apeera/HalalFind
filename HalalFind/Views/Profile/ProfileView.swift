import SwiftUI

struct ProfileView: View {
    @Environment(AuthService.self) private var auth
    @State private var showEmailAuth = false
    @State private var showSignOutConfirm = false
    @State private var errorMessage: String?

    var body: some View {
        NavigationStack {
            switch auth.state {
            case .loading:
                ProgressView()
                    .navigationTitle("Profile")

            case .signedIn:
                signedInView
                    .navigationTitle("Profile")

            case .signedOut, .guest:
                AuthSelectionView()
                    .navigationTitle("")
                    .navigationBarTitleDisplayMode(.inline)
            }
        }
    }

    private var signedInView: some View {
        List {
            Section {
                HStack(spacing: 16) {
                    ZStack {
                        Circle()
                            .fill(.green.opacity(0.15))
                            .frame(width: 56, height: 56)
                        Text(avatarInitial)
                            .font(.title2)
                            .fontWeight(.semibold)
                            .foregroundStyle(.green)
                    }
                    VStack(alignment: .leading, spacing: 4) {
                        Text(auth.displayEmail ?? "Account")
                            .font(.headline)
                            .lineLimit(1)
                        Text("HalalFind Member")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                }
                .padding(.vertical, 6)
            }

            Section {
                NavigationLink {
                    SavedListView()
                } label: {
                    Label("Saved Restaurants", systemImage: "heart.fill")
                        .foregroundStyle(.red)
                }
            }

            if let error = errorMessage {
                Section {
                    Text(error)
                        .foregroundStyle(.red)
                        .font(.caption)
                }
            }

            Section {
                Button(role: .destructive) {
                    showSignOutConfirm = true
                } label: {
                    Label("Sign Out", systemImage: "rectangle.portrait.and.arrow.right")
                }
            }
        }
        .confirmationDialog("Sign out of HalalFind?", isPresented: $showSignOutConfirm, titleVisibility: .visible) {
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
    }

    private var avatarInitial: String {
        auth.displayEmail?.first.map(String.init) ?? "?"
    }
}

#Preview {
    ProfileView()
        .environment(AuthService())
}
