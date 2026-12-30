import Foundation
import XCTest
@testable import DogTracking

final class ProfilePersistenceTests: XCTestCase {
    private let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    private var file: URL { root.appendingPathComponent("TrackerProfiles/profiles-v1.json") }
    private let dog = TrackerProfile(id: 7, name: "Seven", tint: .blue)
    private let now = Date(timeIntervalSince1970: 1_700_000_100)

    private func open() -> TrackerProfiles {
        TrackerProfiles(root: root, dataAvailable: { true })
    }

    override func tearDownWithError() throws {
        if FileManager.default.fileExists(atPath: root.path) {
            try FileManager.default.removeItem(at: root)
        }
    }

    func testProfilesSelectionVisibilityAndDuplicateRejection() throws {
        let store = open()
        XCTAssertTrue(store.save(dog, replacing: nil, live: nil))
        let person = TrackerProfile(id: 8, name: "Eight", tint: .red, category: .person)
        XCTAssertTrue(store.save(person, replacing: nil, live: nil))
        XCTAssertFalse(store.save(person, replacing: dog.id, live: nil))
        store.rememberSelection(dog.id)
        store.setShownOnMap(false, for: dog.id)
        let reopened = open()
        XCTAssertEqual(reopened.items.count, 2)
        XCTAssertEqual(reopened.selected, dog.id)
        XCTAssertEqual(reopened.profile(for: 8)?.kind, .person)
        XCTAssertEqual(reopened.profile(for: 8)?.tint, .red)
        XCTAssertFalse(try XCTUnwrap(reopened.profile(for: 7)).shownOnMap)
        XCTAssertTrue(reopened.remove(7))
        XCTAssertNil(open().selected)
        XCTAssertEqual(open().items.map(\.id), [8])
    }

    func testLegacySnapshotSurvivesEdit() throws {
        let store = open()
        XCTAssertNil(store.warning)
        let legacy = """
        {"dogs":[{"id":7,"name":"Old","tint":"blue","last":{"sender":7,
        "point":{"latitude":1,"longitude":2},"received":10}}],"selected":7}
        """
        try Data(legacy.utf8).write(to: file)
        let migrated = open()
        var entry = try XCTUnwrap(migrated.profile(for: 7))
        XCTAssertEqual(entry.kind, .dog)
        XCTAssertTrue(entry.shownOnMap)
        XCTAssertNil(entry.last?.timing)
        XCTAssertNil(entry.last?.point.msl)
        entry.name = "New"
        XCTAssertTrue(migrated.save(entry, replacing: 7, live: nil))
        let saved = try XCTUnwrap(open().profile(for: 7))
        XCTAssertEqual(saved.name, "New")
        XCTAssertEqual(saved.last?.point.longitude, 2)
        XCTAssertEqual(saved.last?.received, Date(timeIntervalSinceReferenceDate: 10))
    }

    func testIndependentReportsAndReplacementClearsBothHeights() throws {
        let store = open()
        let point = TrackerPosition(latitude: 1, longitude: 2, msl: 0, ellipsoid: -7)
        let fix = ReportTiming(source: 1_700_000_001, radio: 1_700_000_002, packetID: 11, now: now)
        let reading = MeshReceiver.Reading(sender: 7, point: point, received: now, timing: fix)
        XCTAssertTrue(store.save(dog, replacing: nil, live: reading))
        let battery = ReportTiming(source: 1_700_000_010, radio: 1_700_000_011, now: now)
        store.recordBattery(sender: 7, level: 0, received: now.addingTimeInterval(5), timing: battery)
        store.recordBattery(sender: 7, level: 99, received: now.addingTimeInterval(6), timing: fix)
        let previous = try XCTUnwrap(open().profile(for: 7)?.last)
        XCTAssertEqual(previous.point.msl, 0)
        XCTAssertEqual(previous.point.ellipsoid, -7)
        XCTAssertEqual(previous.received, now)
        XCTAssertEqual(previous.timing?.source, fix.source)
        let next = ReportTiming(source: 1_700_000_020, radio: 1_700_000_021, packetID: 12, now: now)
        store.record(.init(sender: 7, point: .init(latitude: 3, longitude: 4),
                           received: now.addingTimeInterval(10), timing: next))
        let saved = try XCTUnwrap(open().profile(for: 7))
        XCTAssertEqual(saved.last?.point.latitude, 3)
        XCTAssertNil(saved.last?.point.msl)
        XCTAssertNil(saved.last?.point.ellipsoid)
        XCTAssertEqual(saved.last?.timing?.packetID, 12)
        XCTAssertEqual(saved.last?.timing?.radio, next.radio)
        XCTAssertEqual(saved.battery?.level, 0)
        XCTAssertEqual(saved.battery?.received, now.addingTimeInterval(5))
        XCTAssertEqual(saved.battery?.timing?.source, battery.source)
        XCTAssertEqual(saved.battery?.timing?.radio, battery.radio)
    }

    func testChangingIdentityDoesNotTransferReadings() throws {
        let store = open()
        let live = MeshReceiver.Reading(sender: 7, point: .init(latitude: 1, longitude: 2), received: now)
        XCTAssertTrue(store.save(dog, replacing: nil, live: live))
        store.recordBattery(sender: 7, level: 42, received: now, timing: .init(source: nil, radio: nil))
        let other = TrackerProfile(id: 9, name: "Nine", tint: .pink, category: .station)
        XCTAssertTrue(store.save(other, replacing: 7, live: live))
        let saved = try XCTUnwrap(open().profile(for: 9))
        XCTAssertNil(saved.last)
        XCTAssertNil(saved.battery)
    }

    func testCorruptFileCannotBeOverwritten() throws {
        XCTAssertNil(open().warning)
        let bytes = Data("{broken".utf8)
        try bytes.write(to: file)
        let store = open()
        XCTAssertNotNil(store.warning)
        XCTAssertFalse(store.save(dog, replacing: nil, live: nil))
        store.flush()
        XCTAssertEqual(try Data(contentsOf: file), bytes)
    }

    func testFailedAtomicWriteDoesNotPublishAndCanRetry() throws {
        let store = open()
        // A directory in place of the snapshot fails even on a privileged runner.
        try FileManager.default.createDirectory(at: file, withIntermediateDirectories: false)
        XCTAssertFalse(store.save(dog, replacing: nil, live: nil))
        XCTAssertTrue(store.items.isEmpty)
        XCTAssertNotNil(store.warning)
        try FileManager.default.removeItem(at: file)
        XCTAssertTrue(store.save(dog, replacing: nil, live: nil))
        XCTAssertNil(store.warning)
        XCTAssertEqual(open().selected, 7)
    }

    func testUnavailableStorageDefersLatestSnapshotUntilFlush() throws {
        var available = false
        let store = TrackerProfiles(root: root, dataAvailable: { available })
        XCTAssertTrue(store.save(dog, replacing: nil, live: nil))
        store.setShownOnMap(false, for: 7)
        store.flush()
        XCTAssertFalse(FileManager.default.fileExists(atPath: file.path), "write before unlock")
        available = true
        store.flush()
        XCTAssertFalse(try XCTUnwrap(open().profile(for: 7)).shownOnMap)
    }
}

final class HikingRecoveryTests: XCTestCase {
    private let device = UUID()
    private let firmware = "2.7.26.54e0d8d"
    private let now = Date(timeIntervalSince1970: 1_700_000_100)

    private func recovery(phone: Bool = true) -> HikeRecovery {
        HikeRecovery(device: device, node: 7, phone: phone, mode: phone ? 0 : 1,
                     fixed: false, firmware: firmware)
    }

    private func settings(_ mode: UInt8, fixed: Bool = false) throws -> MeshProtocol.GPSSettings {
        // FromRadio.config → Config.position → fixed_position and gps_mode.
        let data = Data([0x2a, 6, 0x12, 4, 0x18, fixed ? 1 : 0, 0x68, mode])
        guard case let .gpsSettings(value)? = MeshProtocol.decode(data, localID: 7) else {
            throw NSError(domain: "Expected GPS settings", code: 1)
        }
        return value
    }

    func testConsentKeyNeedsBothIdentities() {
        let key = MeshReceiver.gpsKey(device: device, node: 7)
        XCTAssertEqual(key, "gps.\(device.uuidString).7")
        XCTAssertNotEqual(key, MeshReceiver.gpsKey(device: UUID(), node: 7))
        XCTAssertNotEqual(key, MeshReceiver.gpsKey(device: device, node: 8))
        XCTAssertNil(MeshReceiver.gpsKey(device: nil, node: 7))
        for node: UInt32? in [nil, 0, UInt32.max] {
            XCTAssertNil(MeshReceiver.gpsKey(device: device, node: node))
        }
    }

    func testRestoreOnlyWhenAppOwnsDisabledGPS() throws {
        for preference in ["", "phone", "restore", "phoneRestore"] {
            let owned = ["restore", "phoneRestore"].contains(preference)
            let change = MeshReceiver.gpsChange(phone: false, mode: 0, preference: preference)
            XCTAssertEqual(change.write, owned, "restore ownership")
            XCTAssertEqual(MeshReceiver.gpsChange(phone: true, mode: 0, preference: preference).restore, owned)
            for mode: UInt32 in [1, 2] {
                XCTAssertFalse(MeshReceiver.gpsChange(phone: false, mode: mode, preference: preference).write)
            }
        }
        XCTAssertTrue(MeshReceiver.gpsChange(phone: true, mode: 1, preference: "").write)
        XCTAssertNotNil(try settings(0).change(enabled: true, receiver: 7))
        XCTAssertNil(try settings(0, fixed: true).change(enabled: true, receiver: 7))
        XCTAssertNil(try settings(2).change(enabled: true, receiver: 7))
    }

    func testOnlyExactPendingCompletionIsConsumedOnce() {
        let requests: [MeshProtocol.SyncRequest] = [.fast, .nodes, .full]
        for request in requests {
            var pending: MeshProtocol.SyncRequest? = request
            for other in requests where other != request {
                XCTAssertNil(MeshReceiver.consumeCompletion(other.rawValue, pending: &pending))
                XCTAssertEqual(pending, request)
            }
            XCTAssertEqual(MeshReceiver.consumeCompletion(request.rawValue, pending: &pending), request)
            XCTAssertNil(pending)
            XCTAssertNil(MeshReceiver.consumeCompletion(request.rawValue, pending: &pending))
        }
    }

    func testRecoveryRejectsWrongIdentityFirmwareAndMode() throws {
        let original = recovery()
        let disabled = try settings(0)
        func accepts(_ gps: MeshProtocol.GPSSettings?, id: UUID? = nil, node: UInt32? = 7,
                     version: String? = nil, supported: Bool = true, preference: String = "phone") -> Bool {
            original.accepts(device: id ?? device, node: node, firmware: version ?? firmware,
                             settings: gps, supportedGPS: supported, preference: preference)
        }
        XCTAssertTrue(accepts(disabled))
        XCTAssertTrue(accepts(disabled, preference: "phoneRestore"))
        XCTAssertFalse(accepts(disabled, id: UUID()), "changed peripheral")
        XCTAssertFalse(accepts(disabled, node: nil))
        XCTAssertFalse(accepts(disabled, node: 8))
        XCTAssertFalse(accepts(disabled, version: "different"))
        XCTAssertFalse(accepts(disabled, version: ""))
        XCTAssertFalse(accepts(nil))
        XCTAssertFalse(try accepts(settings(0, fixed: true)))
        XCTAssertFalse(try accepts(settings(2)))
        XCTAssertFalse(accepts(disabled, supported: false))
        XCTAssertFalse(accepts(disabled, preference: "restore"))
        XCTAssertTrue(try recovery(phone: false).accepts(device: device, node: 7, firmware: firmware,
            settings: settings(1), supportedGPS: false, preference: ""))
    }

    func testStopExplicitDisconnectAndRetryLimit() {
        var pending = recovery()
        pending.attempts = 3
        func retry(_ hiking: Bool, _ recoverable: Bool, _ reason: String) -> Bool {
            HikeRecovery.canRetry(hiking: hiking, recoverable: recoverable, reason: reason, pending: pending)
        }
        XCTAssertTrue(retry(true, true, "lost"))
        XCTAssertFalse(retry(false, true, "lost"))
        XCTAssertFalse(retry(true, true, ""))
        XCTAssertFalse(retry(true, false, "lost"))
        XCTAssertFalse(HikeRecovery.canRetry(hiking: true, recoverable: true, reason: "lost", pending: nil))
        pending.attempts = 4
        XCTAssertFalse(retry(true, true, "lost"))
        let item = DispatchWorkItem { XCTFail("Cancelled retry ran") }
        var queued: DispatchWorkItem? = item
        HikeRecovery.cancelRetry(&queued)
        XCTAssertNil(queued)
        XCTAssertTrue(item.isCancelled)
        item.perform()
    }

    func testRetryDelayAndExclusiveLinkGates() {
        var pending = recovery()
        func delay(hiking: Bool = true, active: Bool = false, queued: Bool = false,
                   cancelling: Bool = false, powered: Bool = true) -> TimeInterval? {
            pending.retryDelay(hiking: hiking, hasActiveLink: active, retryQueued: queued,
                               cancelling: cancelling, poweredOn: powered)
        }
        for (attempt, seconds) in [0.0, 3.0, 6.0, 9.0].enumerated() {
            pending.attempts = attempt
            XCTAssertEqual(delay(), seconds)
        }
        XCTAssertNil(delay(hiking: false))
        XCTAssertNil(delay(active: true))
        XCTAssertNil(delay(queued: true))
        XCTAssertNil(delay(cancelling: true))
        XCTAssertNil(delay(powered: false))
    }

    func testRetryCallbackProtectsNewSessionAndReleasesBlockedWork() {
        let epoch = UUID()
        func action(stale: Bool = false, stopped: Bool = false, powered: Bool = true,
                    active: Bool = false) -> HikeRecovery.RetryAction {
            HikeRecovery.retryAction(scheduledEpoch: stale ? UUID() : epoch, currentEpoch: epoch,
                                     pending: stopped ? nil : recovery(), poweredOn: powered, hasActiveLink: active)
        }
        XCTAssertEqual(action(stale: true), .ignore)
        XCTAssertEqual(action(stopped: true), .ignore)
        XCTAssertEqual(action(stale: true, powered: false), .ignore)
        XCTAssertEqual(action(powered: false), .release)
        XCTAssertEqual(action(active: true), .release)
        XCTAssertEqual(action(), .reconnect)
    }

    private func health(phone: Bool, fixAge: Double?, writeAge: Double? = nil,
                        started: Double? = 100, connected: Bool = true,
                        pending: HikeRecovery? = nil) -> HikingHealth {
        func past(_ age: Double) -> Date { now.addingTimeInterval(-age) }
        return HikingHealth(recovery: pending, bluetoothReady: false, connected: connected,
                            hikeStart: started.map(past), usePhone: phone, phoneFix: fixAge.map(past),
                            lastSupply: writeAge.map(past),
                            receiver: (.init(latitude: 1, longitude: 2), fixAge.map(past)), now: now)
    }

    func testPhoneFixAndWriteDeadlinesAreIndependent() {
        XCTAssertFalse(health(phone: true, fixAge: 29, writeAge: 89).degraded)
        XCTAssertTrue(health(phone: true, fixAge: 30, writeAge: 0).degraded)
        XCTAssertTrue(health(phone: true, fixAge: nil, writeAge: 0).degraded)
        XCTAssertTrue(health(phone: true, fixAge: 0, writeAge: 90).degraded)
        XCTAssertFalse(health(phone: true, fixAge: 0, started: 89).degraded)
        XCTAssertTrue(health(phone: true, fixAge: 0, started: 90).degraded)
    }

    func testReceiverAndRecoveryHealth() {
        XCTAssertFalse(health(phone: false, fixAge: 89).degraded)
        XCTAssertTrue(health(phone: false, fixAge: 90).degraded)
        XCTAssertTrue(health(phone: false, fixAge: nil).degraded)
        XCTAssertEqual(health(phone: false, fixAge: 0, started: nil).title, "Inactive")
        XCTAssertEqual(health(phone: false, fixAge: 0, connected: false).title, "Disconnected")
        let waiting = health(phone: true, fixAge: 0, connected: false, pending: recovery())
        XCTAssertTrue(waiting.degraded)
        XCTAssertEqual(waiting.title, "Hiking • Reconnecting")
        XCTAssertTrue(waiting.detail.contains("Waiting for Bluetooth"))
    }
}
