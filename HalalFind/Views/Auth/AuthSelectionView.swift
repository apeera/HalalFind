import SwiftUI
import AuthenticationServices

struct AuthSelectionView: View {
    // The Profile tab passes false: the user is already browsing there, so
    // "Continue as Guest" would just set .guest — a state functionally identical
    // to .signedOut everywhere in the app — and the screen wouldn't change,
    // which reads as a broken button. Guest only means something in the
    // favorite-tap AuthPromptView sheet, which has its own guest handling.
    var showGuestOption: Bool = true

    @Environment(AuthService.self) private var auth
    @State private var showEmail = false
    @State private var errorMessage: String?

    var body: some View {
        VStack(spacing: 20) {
            Image(systemName: "fork.knife.circle.fill")
                .font(.system(size: 64))
                .foregroundStyle(.hfHalal)

            Text("Bismillah Eats")
                .font(.largeTitle)
                .fontWeight(.bold)

            Text("Discover halal food near you")
                .font(.subheadline)
                .foregroundStyle(.secondary)

            Spacer().frame(height: 8)

            SignInWithAppleButton(.signIn) { request in
                auth.prepareAppleRequest(request)
            } onCompletion: { result in
                Task {
                    do {
                        try await auth.handleAppleCompletion(result)
                    } catch {
                        errorMessage = error.localizedDescription
                    }
                }
            }
            .signInWithAppleButtonStyle(.black)
            .frame(height: 50)

            // DEBUG-ONLY email sign-in. Shipped builds are Sign in with Apple
            // only: there is no password-reset flow, so a forgotten password
            // would lock a user out of their favorites with no self-service
            // recovery. Kept for simulator/dev testing, where Sign in with Apple
            // needs an Apple ID signed into the device. To ship email for real,
            // build reset (Supabase resetPasswordForEmail + deep link) first.
            #if DEBUG
            HStack {
                VStack { Divider() }
                Text("or")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .padding(.horizontal, 8)
                VStack { Divider() }
            }

            Button {
                showEmail = true
            } label: {
                Label("Continue with Email (debug)", systemImage: "envelope.fill")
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
                    .multilineTextAlignment(.center)
            }

            if showGuestOption {
                Button("Continue as Guest") {
                    auth.continueAsGuest()
                }
                .font(.subheadline)
                .foregroundStyle(.secondary)
                .padding(.top, 4)
            }
        }
        .padding(.horizontal, 32)
        .sheet(isPresented: $showEmail) {
            EmailAuthView()
        }
    }
}

#Preview {
    AuthSelectionView()
        .environment(AuthService())
}
