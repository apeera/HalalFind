import Foundation
import Supabase
import AuthenticationServices
import CryptoKit

@Observable
@MainActor
final class AuthService {

    enum State {
        case loading
        case signedOut
        case guest
        case signedIn(User)
    }

    var state: State = .loading
    var errorMessage: String?

    var isSignedIn: Bool {
        if case .signedIn = state { return true }
        return false
    }

    var isGuest: Bool {
        if case .guest = state { return true }
        return false
    }

    var requiresAuth: Bool { !isSignedIn }

    var currentUser: User? {
        if case .signedIn(let user) = state { return user }
        return nil
    }

    var currentUserID: UUID? { currentUser?.id }
    var displayEmail: String? { currentUser?.email }

    private var client: SupabaseClient? { SupabaseService.shared.client }
    private var pendingNonce: String?

    func initialize() async {
        guard let client else {
            state = .signedOut
            return
        }
        if let session = try? await client.auth.session {
            state = .signedIn(session.user)
        } else {
            state = .signedOut
        }
        Task { [weak self] in
            for await (event, session) in client.auth.authStateChanges {
                guard let self else { return }
                await MainActor.run {
                    switch event {
                    case .signedIn:
                        if let user = session?.user { self.state = .signedIn(user) }
                    case .signedOut:
                        self.state = .signedOut
                    case .tokenRefreshed:
                        if let user = session?.user { self.state = .signedIn(user) }
                    default:
                        break
                    }
                }
            }
        }
    }

    func prepareAppleRequest(_ request: ASAuthorizationAppleIDRequest) {
        let nonce = randomNonceString()
        pendingNonce = nonce
        request.requestedScopes = [.fullName, .email]
        request.nonce = sha256(nonce)
    }

    func handleAppleCompletion(_ result: Result<ASAuthorization, Error>) async throws {
        guard let client else { throw AppError.notConfigured }
        guard let nonce = pendingNonce else { throw AuthError.missingNonce }
        pendingNonce = nil

        switch result {
        case .success(let authorization):
            guard
                let credential = authorization.credential as? ASAuthorizationAppleIDCredential,
                let tokenData = credential.identityToken,
                let idToken = String(data: tokenData, encoding: .utf8)
            else { throw AuthError.appleSignInFailed }
            let session = try await client.auth.signInWithIdToken(
                credentials: OpenIDConnectCredentials(provider: .apple, idToken: idToken, nonce: nonce)
            )
            state = .signedIn(session.user)
        case .failure(let error):
            throw error
        }
    }

    func signIn(email: String, password: String) async throws {
        guard let client else { throw AppError.notConfigured }
        let session = try await client.auth.signIn(email: email, password: password)
        state = .signedIn(session.user)
    }

    func signUp(email: String, password: String) async throws {
        guard let client else { throw AppError.notConfigured }
        let session = try await client.auth.signUp(email: email, password: password)
        state = .signedIn(session.user)
    }

    func continueAsGuest() {
        state = .guest
    }

    func signOut() async throws {
        guard let client else {
            state = .signedOut
            return
        }
        try await client.auth.signOut()
        state = .signedOut
    }

    // Permanently delete the signed-in user's account (App Store 5.1.1(v)).
    // Runs server-side via the delete-account Edge Function (service role →
    // Admin API), which derives the user from the JWT and cascades favorites.
    // A local sign-out alone does NOT satisfy the guideline.
    func deleteAccount() async throws {
        guard let client else { throw AppError.notConfigured }
        let result: DeleteAccountResponse = try await client.functions.invoke(
            "delete-account", options: FunctionInvokeOptions()
        )
        guard result.success else { throw AuthError.deletionFailed }
        try? await client.auth.signOut()
        state = .signedOut
    }

    // MARK: - Private helpers

    private func randomNonceString(length: Int = 32) -> String {
        let charset: [Character] = Array(
            "0123456789ABCDEFGHIJKLMNOPQRSTUVXYZabcdefghijklmnopqrstuvwxyz-._"
        )
        var result = [Character]()
        result.reserveCapacity(length)
        var remaining = length
        while remaining > 0 {
            var randoms = [UInt8](repeating: 0, count: 16)
            _ = SecRandomCopyBytes(kSecRandomDefault, randoms.count, &randoms)
            randoms.forEach { byte in
                guard remaining > 0, byte < charset.count else { return }
                result.append(charset[Int(byte)])
                remaining -= 1
            }
        }
        return String(result)
    }

    private func sha256(_ input: String) -> String {
        SHA256.hash(data: Data(input.utf8))
            .map { String(format: "%02x", $0) }
            .joined()
    }
}

enum AuthError: LocalizedError {
    case appleSignInFailed
    case missingNonce
    case deletionFailed

    var errorDescription: String? {
        switch self {
        case .appleSignInFailed: "Apple Sign In failed. Please try again."
        case .missingNonce: "Authentication error. Please try again."
        case .deletionFailed: "Couldn't delete your account. Please try again."
        }
    }
}

private struct DeleteAccountResponse: Decodable {
    let success: Bool
}
