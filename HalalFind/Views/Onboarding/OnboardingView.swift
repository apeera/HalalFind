import SwiftUI

struct OnboardingView: View {
    @Environment(LocationService.self) private var locationService
    @Binding var isComplete: Bool
    @State private var page = 0

    var body: some View {
        TabView(selection: $page) {
            WelcomePage()
                .tag(0)
            HiddenHalalPage()
                .tag(1)
            LocationPage(isComplete: $isComplete)
                .tag(2)
        }
        .tabViewStyle(.page(indexDisplayMode: .always))
        .indexViewStyle(.page(backgroundDisplayMode: .always))
        .tint(.hfHalal)
        .overlay(alignment: .topTrailing) {
            if page < 2 {
                Button("Skip") { isComplete = true }
                    .foregroundStyle(.secondary)
                    .padding(.top, 56)
                    .padding(.trailing, 24)
            }
        }
    }
}

// MARK: - Pages

private struct WelcomePage: View {
    var body: some View {
        VStack(spacing: 32) {
            Spacer()
            Image(systemName: "fork.knife.circle.fill")
                .font(.system(size: 96))
                .foregroundStyle(.hfHalal)
            VStack(spacing: 12) {
                Text("HalalFind")
                    .font(.largeTitle)
                    .fontWeight(.bold)
                Text("Discover halal restaurants\nnear you in Chicago")
                    .font(.title3)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
            }
            Spacer()
            Spacer()
        }
        .padding(.horizontal, 32)
    }
}

private struct HiddenHalalPage: View {
    var body: some View {
        VStack(spacing: 32) {
            Spacer()
            HStack(spacing: 20) {
                VStack(spacing: 8) {
                    Text("✅")
                        .font(.system(size: 48))
                    Text("Fully Halal")
                        .font(.headline)
                    Text("Certified halal\nrestaurants")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                }
                .frame(maxWidth: .infinity)
                .padding()
                .background(.hfHalal.opacity(0.08), in: RoundedRectangle(cornerRadius: 16))

                VStack(spacing: 8) {
                    Text("🟡")
                        .font(.system(size: 48))
                    Text("Hidden Halal")
                        .font(.headline)
                    Text("Halal dishes at\nnon-halal spots")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                }
                .frame(maxWidth: .infinity)
                .padding()
                .background(.hfHidden.opacity(0.08), in: RoundedRectangle(cornerRadius: 16))
            }
            .padding(.horizontal, 24)

            VStack(spacing: 8) {
                Text("Two Ways to Find Halal")
                    .font(.title2)
                    .fontWeight(.bold)
                Text("We track certified halal restaurants AND non-halal restaurants that secretly carry halal dishes — so you never miss a spot.")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
                    .padding(.horizontal, 16)
            }
            Spacer()
            Spacer()
        }
    }
}

private struct LocationPage: View {
    @Environment(LocationService.self) private var locationService
    @Binding var isComplete: Bool

    var body: some View {
        VStack(spacing: 32) {
            Spacer()
            Image(systemName: "location.circle.fill")
                .font(.system(size: 96))
                .foregroundStyle(.hfHalal)
            VStack(spacing: 12) {
                Text("Find Halal Nearby")
                    .font(.title2)
                    .fontWeight(.bold)
                Text("Allow location access to see halal restaurants sorted by distance.")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
                    .padding(.horizontal, 16)
            }
            Spacer()
            VStack(spacing: 12) {
                Button {
                    locationService.requestPermission()
                    isComplete = true
                } label: {
                    Text("Allow Location Access")
                        .fontWeight(.semibold)
                        .frame(maxWidth: .infinity)
                        .frame(height: 52)
                }
                .buttonStyle(.borderedProminent)
                .tint(.hfHalal)

                Button("Not Now") { isComplete = true }
                    .foregroundStyle(.secondary)
            }
            .padding(.horizontal, 32)
            .padding(.bottom, 48)
        }
    }
}

#Preview {
    OnboardingView(isComplete: .constant(false))
        .environment(LocationService())
}
