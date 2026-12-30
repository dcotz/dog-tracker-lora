import Foundation
import XCTest
@testable import DogTracking

/// Feed wire bytes to the production decoder. No BLE manager, live radio or saved profiles.
final class PacketReplayTests: XCTestCase {
    private struct Frame: Decodable { let fromRadioHex: String }
    private typealias Sample = (sender: UInt32, point: TrackerPosition?, timing: ReportTiming)
    private var frames = [String: Data]()
    private let sender: UInt32 = 0x20000001
    private let epoch = Date(timeIntervalSince1970: 1_700_000_000)

    override func setUpWithError() throws {
        let url = try XCTUnwrap(Bundle(for: PacketReplayTests.self)
            .url(forResource: "frames", withExtension: "json"))
        let records = try JSONDecoder().decode([String: Frame].self, from: Data(contentsOf: url))
        for (name, frame) in records {
            frames[name] = try wireBytes(frame.fromRadioHex)
        }
    }

    private func wireBytes(_ text: String) throws -> Data {
        var hex = text[...]
        var bytes = Data()
        XCTAssertTrue(hex.count.isMultiple(of: 2))
        while !hex.isEmpty {
            bytes.append(try XCTUnwrap(UInt8(hex.prefix(2), radix: 16)))
            hex = hex.dropFirst(2)
        }
        return bytes
    }

    private func frame(_ name: String) throws -> Data {
        try XCTUnwrap(frames[name], name)
    }

    private func decode(_ data: Data) -> MeshProtocol.Event? {
        MeshProtocol.decode(data, localID: 0x10000001)
    }

    private func position(_ data: Data) throws -> Sample {
        guard case let .position(node, point, timing)? = decode(data) else {
            throw NSError(domain: "Expected POSITION_APP", code: 1)
        }
        return (node, point, timing)
    }

    func testTruncatedAndMalformedFramesThenRecovery() throws {
        let valid = try frame("first")
        for length in 0..<valid.count {
            XCTAssertNil(decode(Data(valid.prefix(length))), "Prefix length \(length)")
        }
        // Invalid trailing tag, unterminated length, overflowing varint and unsupported wire type.
        for suffix: [UInt8] in [[0], [0x12, 0x80], [8] + Array(repeating: 255, count: 10), [15]] {
            XCTAssertNil(decode(valid + Data(suffix)))
        }
        XCTAssertEqual(try position(valid).timing.packetID, 11)
    }

    func testPacketIdentityIsScopedToSender() throws {
        let first = try position(frame("first"))
        let replay = try position(frame("replay"))
        let other = try position(frame("same-id-other-node"))
        XCTAssertEqual(first.sender, sender)
        XCTAssertEqual(replay.sender, sender)
        XCTAssertEqual(other.sender, sender + 1)
        XCTAssertEqual(other.timing.packetID, first.timing.packetID)
        let saved = [first.sender: first.timing]
        XCTAssertFalse(replay.timing.advancesPosition(over: saved[replay.sender]))
        XCTAssertTrue(other.timing.advancesPosition(over: saved[other.sender]))
        // A repeated packet ID must still lose when the embedded fix clock advances.
        var duplicate = try frame("stationary-new-fix")
        duplicate[duplicate.count - 9] = 11
        XCTAssertFalse(try position(duplicate).timing.advancesPosition(over: first.timing))
    }

    func testStationaryNewFixAdvances() throws {
        let first = try position(frame("first"))
        let next = try position(frame("stationary-new-fix"))
        let point = try XCTUnwrap(next.point)
        XCTAssertEqual(point.latitude, 0)
        XCTAssertEqual(point.longitude, 1)
        XCTAssertEqual(first.point?.longitude, point.longitude)
        XCTAssertEqual(next.timing.packetID, 12)
        XCTAssertTrue(next.timing.advancesPosition(over: first.timing))
    }

    func testOlderEqualAndUndatedCannotReplaceDatedFix() throws {
        let prior = try position(frame("dated")).timing
        XCTAssertEqual(prior.source, epoch.addingTimeInterval(-20))
        for name in ["older-fix", "same-fix-later-rx", "undated"] {
            let sample = try position(frame(name))
            XCTAssertNotNil(sample.point, name)
            XCTAssertFalse(sample.timing.advancesPosition(over: prior), name)
        }
        XCTAssertTrue(try position(frame("first")).timing.advancesPosition(over: prior))
    }

    func testInvalidAndNoFixEventsBetweenValidPositions() throws {
        let first = try position(frame("first"))
        XCTAssertNotNil(first.point)
        for name in ["unset", "invalid-latitude", "no-fix"] {
            let invalid = try position(frame(name))
            XCTAssertEqual(invalid.sender, sender)
            XCTAssertNil(invalid.point, name)
        }
        let next = try position(frame("stationary-new-fix"))
        XCTAssertNotNil(next.point)
        XCTAssertTrue(next.timing.advancesPosition(over: first.timing))
    }

    func testTwoDimensionalFixDropsHeight() throws {
        var three = try frame("equator")
        // In this frame the fix_type value immediately precedes the fixed32 packet ID.
        XCTAssertEqual(three.suffix(6).first, 2)
        three[three.count - 6] = 3
        XCTAssertEqual(try position(three).point?.msl, 80)
        let flat = try XCTUnwrap(position(frame("equator")).point)
        XCTAssertEqual(flat.latitude, 0)
        XCTAssertNil(flat.msl, "2D MSL")
        XCTAssertNil(flat.ellipsoid)
        XCTAssertEqual(try position(frame("first")).point?.msl, 0)
    }

    func testFixRadioAndImportClocksStayIndependent() throws {
        let sample = try position(frame("first"))
        XCTAssertEqual(sample.timing.source, epoch.addingTimeInterval(-1))
        XCTAssertEqual(sample.timing.radio, epoch)
        let point = try XCTUnwrap(sample.point)
        let reading = MeshReceiver.Reading(sender: sender, point: point,
                                           received: epoch.addingTimeInterval(88), timing: sample.timing)
        XCTAssertNil(reading.warning(at: epoch.addingTimeInterval(88)))
        XCTAssertEqual(reading.warning(at: epoch.addingTimeInterval(89)), "Stale GPS fix")
        let unknown = try position(frame("undated"))
        let imported = MeshReceiver.Reading(sender: sender, point: try XCTUnwrap(unknown.point),
                                            received: epoch, timing: unknown.timing)
        XCTAssertEqual(imported.warning(at: epoch), "Fix time unknown")
        XCTAssertEqual(imported.warning(at: epoch.addingTimeInterval(90)), "Stale report")
    }

    func testInvalidClocksAndReportFallback() throws {
        let original = try frame("first")
        // Last three fields are Position.timestamp, packet ID and rx_time (all fixed32).
        var future = original
        future.replaceSubrange((original.count - 14)..<(original.count - 10), with: [255, 255, 255, 255])
        XCTAssertNil(decode(future))
        var radio = original
        radio.replaceSubrange((original.count - 4)..<original.count, with: [255, 255, 255, 255])
        XCTAssertNil(decode(radio))
        var fallback = original
        fallback[original.count - 15] = 0x25 // Position.time instead of timestamp
        let timing = try position(fallback).timing
        XCTAssertNil(timing.source)
        XCTAssertEqual(timing.report, epoch.addingTimeInterval(-1))
        XCTAssertTrue(timing.advancesPosition(over: try position(frame("dated")).timing))
        XCTAssertEqual(try position(original).timing.source, epoch.addingTimeInterval(-1))
    }

    func testTelemetryPresenceAndSeparateSampleClock() throws {
        XCTAssertNil(decode(try frame("missing-battery")))
        for (index, name) in ["zero-battery", "full-battery", "external-power"].enumerated() {
            guard case let .battery(node, level, timing)? = decode(try frame(name)) else {
                return XCTFail(name)
            }
            XCTAssertEqual(node, sender)
            XCTAssertEqual(level, [UInt32(0), 100, 101][index])
            XCTAssertEqual(timing.source, epoch.addingTimeInterval(Double(index + 1)))
            XCTAssertNil(timing.radio)
        }
    }

    func testGroupTextAndDirectMessageIsolation() throws {
        for name in ["group", "repeated-text"] {
            guard case let .text(channel, node, id, body, rx)? = decode(try frame(name)) else {
                return XCTFail(name)
            }
            XCTAssertEqual(channel, 1)
            XCTAssertEqual(node, sender)
            XCTAssertEqual(id, 51)
            XCTAssertEqual(body, "Caffè ☕")
            XCTAssertEqual(rx, 1_700_000_000)
        }
        XCTAssertNil(decode(try frame("direct")))
    }

    func testLocalPositionDoesNotBecomeRemoteTracker() throws {
        let data = try frame("first")
        guard case let .handheld(point, _, _, _, _)? = MeshProtocol.decode(data, localID: sender) else {
            return XCTFail("Expected local receiver")
        }
        XCTAssertEqual(point?.longitude, 1)
        XCTAssertEqual(try position(data).sender, sender)
    }

    private struct Contract: Decodable {
        struct Step: Decodable {
            let frame: String
            let a: String
            let b: String?
            let battery: String?
            let channels: [Int]
        }
        let extra: [String: String]
        let positions: [String: [Int?]]
        let batteries: [String: [Int?]]
        let text: String
        let steps: [Step]
    }

    func testSharedStateAfterEveryPacket() throws {
        let url = try XCTUnwrap(Bundle(for: PacketReplayTests.self)
            .url(forResource: "contract", withExtension: "json"))
        let contract = try JSONDecoder().decode(Contract.self, from: Data(contentsOf: url))
        XCTAssertEqual(contract.steps.count, 18)
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let profiles = TrackerProfiles(root: root, dataAvailable: { true })
        for node in [sender, sender + 1] {
            let entry = TrackerProfile(id: node, name: "Demo", tint: .blue)
            XCTAssertTrue(profiles.save(entry, replacing: nil, live: nil))
        }
        var chats = [1, 2].map {
            ChannelChat(slot: UInt32($0), name: "Demo", receiver: 0x10000001,
                        fingerprint: "demo", directory: root)
        }

        func seconds(_ date: Date?) -> Int? { date.map { Int($0.timeIntervalSince1970) } }
        func projected(_ node: UInt32) -> [Int?]? {
            guard let last = profiles.profile(for: node)?.last else { return nil }
            let point = last.point
            return [last.timing?.packetID.map { Int($0) }, Int((point.latitude * 1e7).rounded()),
                    Int((point.longitude * 1e7).rounded()), point.msl.map { Int($0) },
                    seconds(last.timing?.source), seconds(last.timing?.radio)]
        }

        for (index, step) in contract.steps.enumerated() {
            let data: Data
            if let hex = contract.extra[step.frame] {
                data = try wireBytes(hex)
            } else {
                data = try frame(step.frame)
            }
            // Supply the saved history and import clock normally provided by the BLE session.
            let received = epoch.addingTimeInterval(Double(100 + index))
            switch decode(data) {
            case let .position(node, point, timing)?:
                if let point, timing.advancesPosition(over: profiles.profile(for: node)?.last?.timing) {
                    profiles.record(.init(sender: node, point: point, received: received, timing: timing))
                }
            case let .battery(node, level, timing)?:
                profiles.recordBattery(sender: node, level: level, received: received, timing: timing)
            case let .text(slot, node, packet, text, rx)?:
                let channel = try XCTUnwrap(chats.firstIndex { $0.slot == slot })
                _ = chats[channel].receive(text, sender: node, packet: packet, received: rx, duringSetup: false)
            case nil:
                XCTAssertTrue(["missing-battery", "direct"].contains(step.frame), step.frame)
            default:
                XCTFail(step.frame)
            }
            XCTAssertEqual(projected(sender), contract.positions[step.a], step.frame)
            XCTAssertEqual(projected(sender + 1), step.b.flatMap { contract.positions[$0] }, step.frame)
            let cell: [Int?]? = profiles.profile(for: sender)?.battery.map {
                [Int($0.level), seconds($0.timing?.source), seconds($0.timing?.radio)]
            }
            XCTAssertEqual(cell, step.battery.flatMap { contract.batteries[$0] }, step.frame)
            XCTAssertNil(profiles.profile(for: sender + 1)?.battery)
            XCTAssertEqual(chats.map { $0.messages.count }, step.channels, step.frame)
            for chat in chats {
                XCTAssertTrue(chat.messages.allSatisfy { $0.sender == sender && $0.text == contract.text })
            }
        }
    }
}
