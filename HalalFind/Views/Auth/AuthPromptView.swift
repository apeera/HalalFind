import SwiftUI
import AuthenticationServices

struct AuthPromptView: View {
    // Defaults describe the favorites flow (the original caller). Other features
    // pass their own copy so the prompt always names the thing the user just
    // tapped — e.g. Find My Meal shouldn't ask them to "Save Your Favorites".
    var icon: String = "heart.fill"
    var iconColor: Color = .red
    var title: String = "Save Your Favorites"
    var message: String = "Create a free account to save halal spots and sync them across your devices."

    @Environment(AuthService.self) private var auth
    @Environment(\.dismiss) private var dismiss
    @State private var showEmail = false
    @State private var errorMessage: String?

    var body: some View {
        NavigationStack {
            VStack(spacing: 24) {
                Spacer()

                Image(systemName: icon)
                    .font(.system(size: 52))
                    .foregroundStyle(iconColor)

                VStack(spacing: 8) {
                    Text(title)
                        .font(.title2)
                        .fontWeight(.bold)

                    Text(message)
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                        .padding(.horizontal, 16)
                }

                Spacer()

                VStack(spacing: 12) {
                    SignInWithAppleButton(.signIn) { request in
                        auth.prepareAppleRequest(request)
                    } onCompletion: { result in
                        Task {
                            do {
                                try await auth.handleAppleCompletion(result)
                                dismiss()
                            } catch {
                                errorMessage = error.localizedDescription
                            }
                        }
                    }
                    .signInWithAppleButtonStyle(.black)
                    .frame(height: 50)

                    // DEBUG-ONLY — see AuthSelectionView for why email sign-in
                    // doesn't ship (no password-reset flow).
                    #if DEBUG
                    Button {
                        showEmail = true
                    } label: {
                        Label("Sign Up with Email (debug)", systemImage: "envelope.fill")
                            .frame(maxWidth: .infinity)
                            .frame(height: 50)
                    }
                    .buttonStyle(.bordered)
                    .tint(.primary)
                    #endif

                    if let error = errorMessage {
                        Text(error)
                            .font(.caption)
                            .foregroundStyle(.red)
                    }
                }
                .padding(.horizontal, 32)
                .padding(.bottom, 32)
            }
            .navigationTitle("")
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Not Now") { dismiss() }
                }
            }
        }
        .sheet(isPresented: $showEmail) {
            EmailAuthView()
        }
    }
}

#Preview {
    AuthPromptView()
        .environment(AuthService())
}
