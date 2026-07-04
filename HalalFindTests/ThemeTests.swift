import XCTest
import SwiftUI
@testable import HalalFind

final class ThemeTests: XCTestCase {

    // MARK: - Freshness (the verification-recency cue)

    func testFreshnessDaysSince() {
        let tenDaysAgo = Calendar.current.date(byAdding: .day, value: -10, to: Date())
        XCTAssertEqual(Freshness.daysSince(tenDaysAgo), 10)
        XCTAssertNil(Freshness.daysSince(nil))
    }

    func testFreshnessColorCoolsWithAge() {
        let cal = Calendar.current
        let fresh = cal.date(byAdding: .day, value: -5, to: Date())
        let aging = cal.date(byAdding: .day, value: -30, to: Date())
        let stale = cal.date(byAdding: .day, value: -120, to: Date())
        XCTAssertEqual(Freshness.color(fresh), .hfHalal)
        XCTAssertEqual(Freshness.color(aging), .hfHidden)
        XCTAssertEqual(Freshness.color(stale), .gray)
        XCTAssertEqual(Freshness.color(nil), .gray, "never-verified must read as gray, not fresh")
    }

    func testFreshnessLabelNilWhenNeverVerified() {
        XCTAssertNil(Freshness.label(nil))
        XCTAssertNotNil(Freshness.label(Date()))
    }

    // MARK: - Status visual language (colorblind-safety invariants)

    func testEveryStatusHasADistinctPinGlyph() {
        // Green vs orange is the exact pair deuteranopic users confuse — the
        // glyph, not the hue, must carry the status. Distinctness is load-bearing.
        let glyphs = HalalStatus.allCases.map(\.pinSymbol)
        XCTAssertEqual(Set(glyphs).count, HalalStatus.allCases.count)
    }

    func testEveryStatusHasADistinctColor() {
        let colors = HalalStatus.allCases.map(\.color)
        XCTAssertEqual(Set(colors.map(String.init(describing:))).count, HalalStatus.allCases.count)
    }

    func testStatusTaglinesNeverOverstate() {
        // The partial tagline must warn, never read as a blanket endorsement.
        XCTAssertTrue(HalalStatus.partialHalal.shortTagline.lowercased().contains("some"))
        XCTAssertTrue(HalalStatus.unverified.shortTagline.lowercased().contains("not yet"))
    }

    // MARK: - AI reason sanitizer (prompt-injection display defense)

    @MainActor
    func testSanitizeReasonStripsControlAndBidiCharacters() {
        let hostile = "Nice spot\u{202E}evil\u{0007} bell\u{200B}zw"
        let cleaned = AIService.sanitizeReason(hostile)
        XCTAssertFalse(cleaned.contains("\u{202E}"), "bidi override must be stripped")
        XCTAssertFalse(cleaned.contains("\u{0007}"))
        XCTAssertFalse(cleaned.contains("\u{200B}"))
    }

    @MainActor
    func testSanitizeReasonCapsLength() {
        let long = String(repeating: "a", count: 5_000)
        XCTAssertLessThanOrEqual(AIService.sanitizeReason(long).count, 200)
    }
}
