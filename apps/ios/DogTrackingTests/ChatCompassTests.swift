import CoreLocation
import SwiftUI
import UIKit
import XCTest
@testable import DogTracking

final class ChatTests: XCTestCase {
    private let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)

    override func tearDownWithError() throws {
        if FileManager.default.fileExists(atPath: directory.path) {
            try FileManager.default.removeItem(at: directory)
        }
    }

    private func open() -> ChannelChat {
        ChannelChat(slot: 1, name: "Synthetic", receiver: 7, fingerprint: "abc", directory: directory)
    }

    private func alert(_ chat: inout ChannelChat, packet: UInt32, sender: UInt32 = 8,
                       connected: Bool = true, hiking: Bool = true) -> Bool {
        let added = chat.receive("Ping", sender: sender, packet: packet, received: 1_700_000_000,
                                 duringSetup: !connected)
        return MeshReceiver.shouldAlert(added: added, connected: connected, hiking: hiking)
    }

    func testReplayAcrossRestartAndReadState() throws {
        var chat = open()
        XCTAssertTrue(alert(&chat, packet: 11))
        XCTAssertFalse(alert(&chat, packet: 11))
        XCTAssertTrue(alert(&chat, packet: 11, sender: 9))
        XCTAssertTrue(alert(&chat, packet: 12))
        XCTAssertFalse(chat.storageIssue)
        var restored = open()
        XCTAssertNotEqual(chat.id, restored.id)
        XCTAssertEqual(restored.unread, 3)
        XCTAssertFalse(alert(&restored, packet: 11))
        let first = try XCTUnwrap(restored.messages.first)
        XCTAssertTrue(first.radioTime)
        XCTAssertEqual(first.date, Date(timeIntervalSince1970: 1_700_000_000))
        restored.markRead()
        var read = open()
        XCTAssertEqual(read.unread, 0)
        XCTAssertFalse(alert(&read, packet: 11))
        XCTAssertEqual(read.unread, 0)
    }

    func testSetupAndNonHikingMessagesDoNotAlert() {
        var chat = open()
        XCTAssertFalse(alert(&chat, packet: 1, connected: false))
        XCTAssertEqual(chat.messages.first?.duringSetup, true)
        XCTAssertFalse(alert(&chat, packet: 1), "setup replay")
        XCTAssertFalse(alert(&chat, packet: 2, hiking: false))
        XCTAssertEqual(chat.unread, 2)
        XCTAssertTrue(alert(&chat, packet: 3))
    }

    func testMissingIdentityAndInvalidRadioClock() {
        var chat = open()
        for time: UInt32? in [nil, 0, UInt32.max] {
            XCTAssertTrue(chat.receive("Ping", sender: 8, packet: 0, received: time, duringSetup: false))
        }
        XCTAssertEqual(chat.messages.count, 3)
        XCTAssertTrue(chat.messages.allSatisfy { !$0.radioTime })
    }

    func testRetentionBoundsDuplicateWindow() {
        var chat = open()
        for packet: UInt32 in 1...100 { XCTAssertTrue(alert(&chat, packet: packet)) }
        XCTAssertFalse(alert(&chat, packet: 1))
        XCTAssertTrue(alert(&chat, packet: 101))
        var restored = open()
        XCTAssertEqual(restored.messages.count, 100)
        XCTAssertEqual(restored.messages.first?.packet, 2)
        XCTAssertFalse(alert(&restored, packet: 2))
        // Eviction removes the only deduplication record. No unbounded ID archive.
        XCTAssertTrue(alert(&restored, packet: 1))
        XCTAssertEqual(restored.messages.first?.packet, 3)
    }

    func testRetentionRequiresReceiverSlotAndChannelFingerprint() {
        var chat = open()
        XCTAssertTrue(alert(&chat, packet: 42))
        var retained = [chat.historyKey: chat]
        for (receiver, slot, fingerprint): (UInt32, UInt32, String) in [(7, 1, "xyz"), (7, 2, "abc"), (9, 1, "abc")] {
            var other = ChannelChat.resume(slot: slot, name: "Synthetic", receiver: receiver,
                                           fingerprint: fingerprint, retained: &retained, directory: directory)
            XCTAssertTrue(other.messages.isEmpty)
            XCTAssertTrue(alert(&other, packet: 42))
            XCTAssertEqual(retained.count, 1)
        }
        var same = ChannelChat.resume(slot: 1, name: "Synthetic", receiver: 7, fingerprint: "abc",
                                      retained: &retained, directory: directory)
        XCTAssertEqual(same.id, chat.id)
        XCTAssertTrue(retained.isEmpty)
        XCTAssertFalse(alert(&same, packet: 42))
    }

    func testInterruptedSubmissionAndUnknownOutcomeAfterRestart() throws {
        var chat = open()
        let message = ChannelChat.Message(sender: 7, packet: 0, text: "Test", delivery: "Sending to handheld…")
        chat.append(message)
        XCTAssertEqual(open().messages.first?.delivery, "Delivery unknown")
        let reason = "Timed out • reconnect before sending again"
        let status = MeshReceiver.interruptedStatus(reason, textResult: nil, positionQueued: true)
        XCTAssertEqual(status, "Text unconfirmed • Position not sent • " + reason)
        chat.finish(message.id, status: status)
        chat.finish(UUID(), status: "sent to handheld")
        XCTAssertEqual(open().messages.first?.delivery, status)
        for interruption in [reason, "Disconnected"] {
            XCTAssertEqual(MeshReceiver.interruptedStatus(interruption, textResult: nil, positionQueued: false),
                           "Transmission unconfirmed • " + interruption)
        }
        XCTAssertEqual(MeshReceiver.interruptedStatus(reason, textResult: "Text sent to handheld", positionQueued: false),
                       "Text sent to handheld • Position unconfirmed • " + reason)
    }

    func testSubmissionWireAndByteLimits() throws {
        func encode(_ text: String, slot: UInt32 = 1, hops: UInt32 = 3, limit: Int = 512) -> Data? {
            MeshReceiver.messageData(text, slot: slot, hops: hops, limit: limit)
        }
        // ToRadio.packet: broadcast destination, slot 1, decoded TEXT_MESSAGE_APP, three hops.
        XCTAssertEqual(encode("A"), Data([10, 16, 21, 255, 255, 255, 255, 24, 1, 34, 5, 8, 1, 18, 1, 65, 72, 3]))
        let text = String(repeating: "é", count: 100)
        let bytes = try XCTUnwrap(encode(text))
        XCTAssertNil(encode(text + "a"))
        XCTAssertNil(encode(text, limit: bytes.count - 1))
        XCTAssertEqual(encode(text, limit: bytes.count), bytes)
        XCTAssertNil(encode(" \n\t"))
        XCTAssertNil(encode("A", slot: 8))
        XCTAssertNil(encode("A", hops: 0))
        XCTAssertNil(encode("A", hops: 8))
    }

    func testAlertEligibilityWithoutPosting() {
        func skip(_ state: UIApplication.State, enabled: Bool = true, blocked: Bool = false,
                  fetch: Bool = false, backgrounded: Bool = false, unlocked: Bool = true) -> String? {
            HikingAlerts.skipReason(enabled: enabled, blocked: blocked, fetching: fetch, state: state,
                                    backgrounded: backgrounded, unlocked: unlocked)
        }
        XCTAssertNil(skip(.background))
        XCTAssertNil(skip(.inactive, backgrounded: true))
        XCTAssertNil(skip(.inactive, unlocked: false))
        XCTAssertNotNil(skip(.inactive))
        XCTAssertNotNil(skip(.active, backgrounded: true))
        XCTAssertNotNil(skip(.background, enabled: false))
        XCTAssertNotNil(skip(.background, blocked: true))
        XCTAssertNotNil(skip(.background, fetch: true))
    }
}

final class CompassTests: XCTestCase {
    private typealias Point = CLLocationCoordinate2D

    func testBearingsAndAntimeridian() throws {
        let origin = Point(latitude: 0, longitude: 0)
        for (lat, lon, degrees): (Double, Double, Double) in [(1, 0, 0), (0, 1, 90), (-1, 0, 180), (0, -1, 270)] {
            let angle = try XCTUnwrap(TrackerCompass.bearing(from: origin, to: Point(latitude: lat, longitude: lon)))
            XCTAssertEqual(angle, degrees, accuracy: 0.0001)
        }
        let west = Point(latitude: 0, longitude: 179.9)
        let east = Point(latitude: 0, longitude: -179.9)
        XCTAssertEqual(try XCTUnwrap(TrackerCompass.bearing(from: west, to: east)), 90, accuracy: 0.001)
        XCTAssertEqual(try XCTUnwrap(TrackerCompass.bearing(from: east, to: west)), 270, accuracy: 0.001)
        XCTAssertNil(TrackerCompass.bearing(from: origin, to: origin))
        XCTAssertNil(TrackerCompass.bearing(from: origin, to: Point(latitude: 0, longitude: 180)))
    }

    func testNorthWrapAndSectorEdges() {
        XCTAssertEqual(TrackerCompass.direction(359.9), "N · 0° true")
        XCTAssertEqual(TrackerCompass.direction(22.49), "N · 22° true")
        XCTAssertEqual(TrackerCompass.direction(22.5), "NE · 23° true")
        XCTAssertEqual(TrackerCompass.direction(337.49), "NW · 337° true")
        XCTAssertEqual(TrackerCompass.direction(337.5), "N · 338° true")
    }

    func testHeadingAccuracyAndAge() {
        let now = Date(timeIntervalSince1970: 1_700_000_000)
        func usable(_ angle: Double, _ accuracy: Double, _ offset: Double) -> Bool {
            TrackerCompass.usableHeading(angle, accuracy: accuracy, timestamp: now.addingTimeInterval(offset), now: now)
        }
        XCTAssertTrue(usable(0, 0, 0))
        XCTAssertTrue(usable(359.99, 30, -9.99))
        for angle in [-1.0, 360, Double.nan, Double.infinity] { XCTAssertFalse(usable(angle, 0, 0)) }
        XCTAssertFalse(usable(0, -1, 0))
        XCTAssertFalse(usable(0, 30.1, 0))
        XCTAssertFalse(usable(0, 0, -10), "expired heading")
        XCTAssertFalse(usable(0, 0, 10))
    }

    func testDistanceFromEquatorialLongitude() {
        let origin = Point(latitude: 0, longitude: 0)
        XCTAssertEqual(PositionReference.distance(origin, origin), "0 m")
        XCTAssertEqual(PositionReference.distance(origin, Point(latitude: 0, longitude: 0.005)), "557 m")
        XCTAssertEqual(PositionReference.distance(origin, Point(latitude: 0, longitude: 0.01)), "1.11 km")
    }

    func testArrowFollowsSelectedProfileTint() {
        var dog = TrackerProfile(id: 7, name: "Seven", tint: .red)
        let person = TrackerProfile(id: 8, name: "Eight", tint: .blue, category: .person)
        let station = TrackerProfile(id: 9, name: "Nine", tint: .teal, category: .station)
        XCTAssertEqual(TrackerCompass.arrowColor(for: dog), Color.red)
        XCTAssertEqual(TrackerCompass.arrowColor(for: person), Color.blue)
        XCTAssertEqual(TrackerCompass.arrowColor(for: station), Color.teal)
        dog.tint = .green
        XCTAssertEqual(TrackerCompass.arrowColor(for: dog), Color.green)
    }
}
