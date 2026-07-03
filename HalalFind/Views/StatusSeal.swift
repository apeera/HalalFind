import SwiftUI

/// The crafted verdict mark — a brand-colored SF Symbol seal that replaces the
/// status emoji (✅🟡⚪️). It reuses the SAME glyph as the map pins
/// (`Theme.pinSymbol`: checkmark / fork / question), so the seal on a card or
/// header and the pin on the map read as one visual language. Tints with the
/// brand color system, stays crisp at any size, and is Dynamic-Type safe —
/// unlike emoji, which don't tint and render differently across iOS versions.
struct StatusSeal: View {
    let status: HalalStatus
    var size: CGFloat = 28

    var body: some View {
        Image(systemName: status.pinSymbol)
            .font(.system(size: size * 0.5, weight: .bold))
            .foregroundStyle(.white)
            .frame(width: size, height: size)
            .background(status.color, in: Circle())
            // The status is always named by an adjacent text label, so the seal
            // itself is decorative to VoiceOver.
            .accessibilityHidden(true)
    }
}

#Preview {
    HStack(spacing: 16) {
        StatusSeal(status: .fullyHalal, size: 44)
        StatusSeal(status: .partialHalal, size: 44)
        StatusSeal(status: .unverified, size: 44)
    }
    .padding()
}
