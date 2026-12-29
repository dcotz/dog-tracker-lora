import XCTest
@testable import DogTracking

final class DomainSmokeTests: XCTestCase {
    private let epoch: UInt32 = 1_700_000_000
    private var reference: Date { Date(timeIntervalSince1970: TimeInterval(epoch)) }

    func testAgeLabelsUseCompletedUnits() {
        let cases = [(-1, "0s"), (59, "59s"), (60, "1min"), (3599, "59min"),
                     (3600, "1hr"), (7200, "2hrs"), (86400, "1d"),
                     (604800, "1wk"), (2592000, "1mo")]
        for (seconds, expected) in cases {
            XCTAssertEqual(ElapsedAge.label(seconds), expected, "Elapsed seconds: \(seconds)")
        }
    }

    func testUnknownAndStaleReceiverFixesStayDistinct() {
        XCTAssertEqual(ReportTiming.originWarning(nil, at: reference), "Receiver fix time unknown")
        let fix = reference.addingTimeInterval(-89)
        XCTAssertNil(ReportTiming.originWarning(fix, at: reference))
        XCTAssertEqual(ReportTiming.originWarning(fix, at: reference.addingTimeInterval(1)),
                       "Stale receiver fix")
    }

    func testInvalidClocksCannotSupplyFixAge() {
        XCTAssertNil(ReportTiming.valid(0, now: reference))
        XCTAssertNil(ReportTiming.valid(epoch + 31, now: reference))
        XCTAssertEqual(ReportTiming.valid(epoch + 30, now: reference),
                       reference.addingTimeInterval(30))
        let report = ReportTiming(source: nil, radio: epoch, report: epoch - 1, now: reference)
        XCTAssertEqual(ReportTiming.age(report.source, at: reference), "Unknown")
        XCTAssertEqual(ReportTiming.age(report.radio, at: reference), "0s ago")
    }

    func testPositionOrderingRejectsReplaysAndOlderFixes() {
        let old = ReportTiming(source: epoch - 20, radio: epoch - 10, packetID: 11, now: reference)
        func advances(_ fix: UInt32, _ packet: UInt32) -> Bool {
            ReportTiming(source: fix, radio: epoch, packetID: packet, now: reference)
                .advancesPosition(over: old)
        }
        XCTAssertFalse(advances(epoch - 1, 11))
        XCTAssertFalse(advances(epoch - 21, 12))
        XCTAssertFalse(advances(epoch - 20, 12))
        XCTAssertTrue(advances(epoch - 1, 12))
    }
}
