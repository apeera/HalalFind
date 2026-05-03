import SwiftUI
import AuthenticationServices

struct AuthPromptView: View {
    @Environment(AuthService.self) private var auth
    @Environment(\.dismiss) private var dismiss
    @State private var showEmail = false
    @State private var errorMessage: String?

    var body: some View {
        NavigationStack {
            VStack(spacing: 24) {
                Spacer()

                Image(systemName: "heart.fill")
                    .font(.system(size: 52))
                    .foregroundStyle(.red)

                VStack(spacing: 8) {
                    Text("Save Your Favorites")
                        .font(.title2)
                        .fontWeight(.bold)

                    Text("Create a free account to save halal spots and sync them across your devices.")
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

                    Button {
                        showEmail = true
                    } label: {
                        Label("Sign Up with Email", systemImage: "envelope.fill")
                            .frame(maxWidth: .infinity)
                            .frame(height: 50)
                    }
                    .buttonStyle(.bordered)
                    .tint(.primary)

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
