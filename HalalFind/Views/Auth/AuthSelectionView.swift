import SwiftUI
import AuthenticationServices

struct AuthSelectionView: View {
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
                Label("Continue with Email", systemImage: "envelope.fill")
                    .frame(maxWidth: .infinity)
                    .frame(height: 50)
            }
            .buttonStyle(.bordered)
            .tint(.primary)

            if let error = errorMessage {
                Text(error)
                    .font(.caption)
                    .foregroundStyle(.red)
                    .multilineTextAlignment(.center)
            }

            Button("Continue as Guest") {
                auth.continueAsGuest()
            }
            .font(.subheadline)
            .foregroundStyle(.secondary)
            .padding(.top, 4)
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
