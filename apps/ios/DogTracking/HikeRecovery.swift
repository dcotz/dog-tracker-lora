import Foundation
import Combine

/// In-memory consent for one hike. Never restore GPS sharing from the log.
struct HikeRecovery {
    let device: UUID
    let node: UInt32
    let phone: Bool
    let mode: UInt32?
    let fixed: Bool?
    let firmware: String
    let since = Date()
    var attempts = 0

    /// Recheck both identifiers and the exact GPS configuration after draining setup.
    /// Phone sharing also requires current support and the stored phone preference.
    func accepts(device: UUID, node: UInt32?, firmware: String, settings: MeshProtocol.GPSSettings?,
                 supportedGPS: Bool, preference: String) -> Bool {
        guard device == self.device, node == self.node, !firmware.isEmpty, firmware == self.firmware,
              let settings, settings.mode == mode, settings.fixed == fixed else { return false }
        return !phone || (supportedGPS && settings.mode != 1 && preference.hasPrefix("phone"))
    }

    /// An explicit disconnect has no failure reason. Never retry after Stop or exhaustion.
    static func canRetry(hiking: Bool, recoverable: Bool, reason: String, pending: HikeRecovery?) -> Bool {
        hiking && recoverable && !reason.isEmpty && (pending?.attempts ?? 4) < 4
    }

    /// A zero delay runs synchronously. A nil delay leaves resumption to the
    /// next Bluetooth state or cancellation callback. canRetry owns the limit.
    func retryDelay(hiking: Bool, hasActiveLink: Bool, retryQueued: Bool,
                    cancelling: Bool, poweredOn: Bool) -> TimeInterval? {
        guard hiking, !hasActiveLink, !retryQueued, !cancelling, poweredOn else { return nil }
        return TimeInterval(attempts * 3)
    }

    enum RetryAction: Equatable {
        case ignore, release, reconnect
    }

    /// A callback from a previous session must never clear a newer work item.
    /// Current work releases its slot even if Bluetooth changed during backoff.
    static func retryAction(scheduledEpoch: UUID, currentEpoch: UUID, pending: HikeRecovery?,
                            poweredOn: Bool, hasActiveLink: Bool) -> RetryAction {
        guard scheduledEpoch == currentEpoch, pending != nil else { return .ignore }
        return poweredOn && !hasActiveLink ? .reconnect : .release
    }

    static func cancelRetry(_ work: inout DispatchWorkItem?) {
        work?.cancel()
        work = nil
    }
}

/// Main-queue breadcrumbs survive suspension and relaunch. Only use fixed event
/// descriptions and numeric error codes, never BLE payloads or device names.
final class HikeHistory: ObservableObject {
    @Published private(set) var lines: [String] = []
    @Published private(set) var failed = false
    private var file: URL?

    init() {
        do {
            var directory = try FileManager.default.url(for: .applicationSupportDirectory,
                in: .userDomainMask, appropriateFor: nil, create: true)
                .appendingPathComponent("HikeDiagnostics", isDirectory: true)
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
            var values = URLResourceValues()
            values.isExcludedFromBackup = true
            try directory.setResourceValues(values)
            let url = directory.appendingPathComponent("events.txt")
            file = url
            if FileManager.default.fileExists(atPath: url.path) {
                lines = try String(contentsOf: url, encoding: .utf8).split(separator: "\n").prefix(80).map(String.init)
            }
        } catch {
            failed = true
            file = nil
        }
        note("App session started")
    }

    func note(_ event: String) {
        lines.insert(Date().ISO8601Format() + "  " + event, at: 0)
        lines = Array(lines.prefix(80))
        save()
    }

    func clear() {
        lines.removeAll()
        save()
    }

    private func save() {
        guard let file else { return }
        do {
            try Data(lines.joined(separator: "\n").utf8).write(to: file,
                options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
            failed = false
        } catch { failed = true }
    }
}
