import XCTest
@testable import HalalFind

final class OpeningHoursTests: XCTestCase {

    private var calendar: Calendar {
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = TimeZone(identifier: "America/Chicago")!
        return cal
    }

    /// A concrete date on a known weekday: 2026-07-06 is a MONDAY.
    private func date(weekdayOffsetFromMonday offset: Int, hour: Int, minute: Int = 0) -> Date {
        var comp = DateComponents()
        comp.year = 2026; comp.month = 7; comp.day = 6 + offset
        comp.hour = hour; comp.minute = minute
        return calendar.date(from: comp)!
    }

    private func period(openDay: Int, openHour: Int, closeDay: Int, closeHour: Int) -> OpeningHours.Period {
        .init(open: .init(day: openDay, hour: openHour, minute: 0),
              close: .init(day: closeDay, hour: closeHour, minute: 0))
    }

    func testOpenDuringNormalHours() {
        // Monday (Google day 1) 11:00–22:00
        let hours = OpeningHours(periods: [period(openDay: 1, openHour: 11, closeDay: 1, closeHour: 22)],
                                 weekdayDescriptions: [])
        XCTAssertTrue(hours.isOpen(at: date(weekdayOffsetFromMonday: 0, hour: 12), calendar: calendar))
        XCTAssertFalse(hours.isOpen(at: date(weekdayOffsetFromMonday: 0, hour: 9), calendar: calendar))
        XCTAssertFalse(hours.isOpen(at: date(weekdayOffsetFromMonday: 0, hour: 23), calendar: calendar))
    }

    func testClosedOnOtherDays() {
        let hours = OpeningHours(periods: [period(openDay: 1, openHour: 11, closeDay: 1, closeHour: 22)],
                                 weekdayDescriptions: [])
        // Tuesday noon — closed.
        XCTAssertFalse(hours.isOpen(at: date(weekdayOffsetFromMonday: 1, hour: 12), calendar: calendar))
    }

    func testOvernightSpan() {
        // Friday (day 5) 18:00 → Saturday (day 6) 02:00
        let hours = OpeningHours(periods: [period(openDay: 5, openHour: 18, closeDay: 6, closeHour: 2)],
                                 weekdayDescriptions: [])
        // Friday 23:00 — open. (2026-07-10 is Friday: offset 4 from Monday.)
        XCTAssertTrue(hours.isOpen(at: date(weekdayOffsetFromMonday: 4, hour: 23), calendar: calendar))
        // Saturday 01:00 — still open (the overnight tail).
        XCTAssertTrue(hours.isOpen(at: date(weekdayOffsetFromMonday: 5, hour: 1), calendar: calendar))
        // Saturday 03:00 — closed.
        XCTAssertFalse(hours.isOpen(at: date(weekdayOffsetFromMonday: 5, hour: 3), calendar: calendar))
    }

    func testSaturdayIntoSundayWrap() {
        // Saturday (day 6) 20:00 → Sunday (day 0) 01:00 wraps the week boundary.
        let hours = OpeningHours(periods: [period(openDay: 6, openHour: 20, closeDay: 0, closeHour: 1)],
                                 weekdayDescriptions: [])
        // Saturday 23:00 — open. (2026-07-11 is Saturday: offset 5.)
        XCTAssertTrue(hours.isOpen(at: date(weekdayOffsetFromMonday: 5, hour: 23), calendar: calendar))
        // Sunday 00:30 — still open. (2026-07-12: offset 6.)
        XCTAssertTrue(hours.isOpen(at: date(weekdayOffsetFromMonday: 6, hour: 0, minute: 30), calendar: calendar))
        // Sunday 02:00 — closed.
        XCTAssertFalse(hours.isOpen(at: date(weekdayOffsetFromMonday: 6, hour: 2), calendar: calendar))
    }

    func testAlwaysOpenPeriod() {
        // Google encodes 24/7 as one open point with no close.
        let hours = OpeningHours(
            periods: [.init(open: .init(day: 0, hour: 0, minute: 0), close: nil)],
            weekdayDescriptions: [])
        XCTAssertTrue(hours.isOpen(at: date(weekdayOffsetFromMonday: 3, hour: 4), calendar: calendar))
    }

    func testNoPeriodsMeansClosed() {
        let hours = OpeningHours(periods: [], weekdayDescriptions: [])
        XCTAssertFalse(hours.isOpen(at: date(weekdayOffsetFromMonday: 0, hour: 12), calendar: calendar))
    }

    func testTodayDescriptionMapsWeekdayCorrectly() {
        // Google orders weekdayDescriptions Monday-first.
        let week = ["Monday: 9 AM–5 PM", "Tuesday: 9 AM–5 PM", "Wednesday: 9 AM–5 PM",
                    "Thursday: 9 AM–5 PM", "Friday: 9 AM–5 PM", "Saturday: Closed", "Sunday: Closed"]
        let hours = OpeningHours(periods: [], weekdayDescriptions: week)
        XCTAssertEqual(hours.todayDescription(for: date(weekdayOffsetFromMonday: 0, hour: 12),
                                              calendar: calendar), "Monday: 9 AM–5 PM")
        XCTAssertEqual(hours.todayDescription(for: date(weekdayOffsetFromMonday: 6, hour: 12),
                                              calendar: calendar), "Sunday: Closed")
    }
}
