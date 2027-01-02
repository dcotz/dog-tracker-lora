import Foundation
import UIKit
import Combine

struct TrackerProfile: Identifiable, Codable {
    enum Kind: String, Codable, CaseIterable {
        case dog, person, station
    }

    enum Tint: String, Codable, CaseIterable {
        case blue, teal, green, orange, pink, purple, red
    }

    let id: UInt32
    var name: String
    var tint: Tint
    // Profiles created before categories were introduced are all dogs.
    var category: Kind?
    var kind: Kind { category ?? .dog }
    // Older snapshots omit this field. Keep their markers visible on upgrade.
    var hiddenOnMap: Bool?
    var shownOnMap: Bool { hiddenOnMap != true }
    var last: MeshReceiver.Reading?
    struct Battery: Codable {
        let level: UInt32
        let received: Date
        var timing: ReportTiming?
    }
    var battery: Battery?

    static func label(_ id: UInt32) -> String {
        String(format: "!%08x", id)
    }

    static func parse(_ input: String) -> UInt32? {
        var text = input.trimmingCharacters(in: .whitespacesAndNewlines)
        if text.first == "!" { text.removeFirst() }
        guard text.count == 8, text.allSatisfy({ $0.isHexDigit }),
              let id = UInt32(text, radix: 16), id != 0, id != UInt32.max else { return nil }
        return id
    }
}

/// One private snapshot for this installation. Never persist the BLE directory or packets.
final class TrackerProfiles: ObservableObject {
    private struct Snapshot: Codable {
        // Keep the original snapshot key so upgrades retain positions and selection.
        enum CodingKeys: String, CodingKey {
            case items = "dogs"
            case selected
        }

        var items: [TrackerProfile] = []
        var selected: UInt32?
    }

    @Published private var snapshot = Snapshot()
    @Published private(set) var warning: String?
    private var file: URL?

    var items: [TrackerProfile] { snapshot.items }
    var selected: UInt32? { snapshot.selected }

    private let dataAvailable: () -> Bool

    /// Use a private support directory by default. Tests can supply a disposable root
    /// and exercise deferred saves without changing device protection settings.
    init(root: URL? = nil, dataAvailable: @escaping () -> Bool = { UIApplication.shared.isProtectedDataAvailable }) {
        self.dataAvailable = dataAvailable
        do {
            let manager = FileManager.default
            let support = try root ?? manager.url(for: .applicationSupportDirectory, in: .userDomainMask,
                                          appropriateFor: nil, create: true)
            var directory = support.appendingPathComponent("TrackerProfiles", isDirectory: true)
            try manager.createDirectory(at: directory, withIntermediateDirectories: true)
            var values = URLResourceValues()
            values.isExcludedFromBackup = true
            try directory.setResourceValues(values)
            let url = directory.appendingPathComponent("profiles-v1.json")
            if manager.fileExists(atPath: url.path) {
                snapshot = try JSONDecoder().decode(Snapshot.self, from: Data(contentsOf: url))
            }
            // Only allow writes after loading succeeded. Never replace unreadable data.
            file = url
        } catch {
            warning = "Profiles unavailable. Unlock the phone and reopen the app. Existing data was left untouched."
        }
    }

    func profile(for node: UInt32?) -> TrackerProfile? {
        items.first { $0.id == node }
    }

    /// Resolve at display time so edits also apply to retained conversations.
    /// Map visibility has no bearing on the identity of a channel sender.
    func chatLabel(for node: UInt32, shortName: String?) -> String {
        let id = TrackerProfile.label(node)
        guard let name = profile(for: node)?.name ?? shortName, !name.isEmpty else { return id }
        return "\(name) · \(id)"
    }

    /// Keep a newer fix received while the edit sheet was open. Never move a fix to a new ID.
    func save(_ entry: TrackerProfile, replacing old: UInt32?, live: MeshReceiver.Reading?,
              select: Bool = true) -> Bool {
        guard entry.id == old || profile(for: entry.id) == nil else { return false }
        var next = snapshot
        var updated = entry
        updated.hiddenOnMap = profile(for: old)?.hiddenOnMap
        updated.battery = profile(for: entry.id)?.battery
        updated.last = live?.sender == entry.id ? live : profile(for: entry.id)?.last
        if let index = next.items.firstIndex(where: { $0.id == old }) {
            next.items[index] = updated
        } else {
            next.items.append(updated)
        }
        if select { next.selected = entry.id }
        return commit(next)
    }

    /// Visibility only affects map presentation. Keep selection and incoming reports intact.
    func setShownOnMap(_ shown: Bool, for id: UInt32) {
        guard let index = items.firstIndex(where: { $0.id == id }),
              items[index].shownOnMap != shown else { return }
        var next = snapshot
        next.items[index].hiddenOnMap = !shown
        _ = commit(next)
    }

    func remove(_ id: UInt32) -> Bool {
        var next = snapshot
        next.items.removeAll { $0.id == id }
        if next.selected == id { next.selected = nil }
        return commit(next)
    }

    func rememberSelection(_ node: UInt32?) {
        let saved = profile(for: node)?.id
        guard saved != selected else { return }
        var next = snapshot
        next.selected = saved
        _ = commit(next)
    }

    /// Telemetry never changes a position timestamp or the selected profile.
    func recordBattery(sender: UInt32, level: UInt32, received: Date, timing: ReportTiming) {
        guard let index = items.firstIndex(where: { $0.id == sender }),
              !timing.precedes(items[index].battery?.timing) else { return }
        var next = snapshot
        next.items[index].battery = .init(level: level, received: received, timing: timing)
        _ = commit(next)
    }

    func record(_ reading: MeshReceiver.Reading) {
        guard let index = items.firstIndex(where: { $0.id == reading.sender }) else { return }
        guard items[index].last?.received != reading.received else { return }
        var next = snapshot
        next.items[index].last = reading
        _ = commit(next)
    }

    // Keep only the latest snapshot while the protected file is inaccessible.
    // Never change the file's protection level to enable locked-screen reception.
    private var pendingSave = false
    func flush() {
        if pendingSave { _ = commit(snapshot) }
    }

    private func commit(_ next: Snapshot) -> Bool {
        guard let file else { return false }
        guard dataAvailable() else {
            snapshot = next
            pendingSave = true
            return true
        }
        do {
            try JSONEncoder().encode(next).write(to: file, options: [.atomic, .completeFileProtection])
            snapshot = next
            pendingSave = false
            warning = nil
            return true
        } catch {
            if !dataAvailable() {
                snapshot = next
                pendingSave = true
                return true
            }
            warning = "Could not save profiles or the latest position. Check available storage and unlock the phone."
            return false
        }
    }
}
