import Foundation
import UIKit

/// A fresh chat ID keeps drafts session-local. Only the bounded transcript survives.
struct ChannelChat: Identifiable {
    struct Message: Identifiable, Codable {
        var id = UUID()
        var date = Date()
        let sender: UInt32
        let packet: UInt32
        let text: String
        var delivery: String?
        var unread = false
        var duringSetup = false
        var radioTime = false
        // Optional so transcripts from before icon badges still decode.
        var hikingAlert: Bool?
    }

    let id = UUID()
    let historyKey: String
    let slot: UInt32
    let name: String
    var title: String { "#\(slot) · \(name)" }
    private(set) var messages: [Message] = []
    var unread: Int { messages.filter(\.unread).count }
    var unreadAlerts: Int { messages.filter { $0.unread && $0.hikingAlert == true }.count }

    mutating func flagLatestAlert() {
        guard let last = messages.indices.last, messages[last].unread else { return }
        messages[last].hikingAlert = true
        save()
    }

    private(set) var storageIssue = false
    private var file: URL?

    private static func folder() throws -> URL {
        try FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask,
                                    appropriateFor: nil, create: true)
            .appendingPathComponent("ChannelHistory", isDirectory: true)
    }

    init(slot: UInt32, name: String, receiver: UInt32, fingerprint: String) {
        historyKey = "\(receiver)-\(slot)-\(fingerprint)"
        self.slot = slot
        self.name = name
        do {
            var directory = try Self.folder()
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
            var values = URLResourceValues()
            values.isExcludedFromBackup = true
            try directory.setResourceValues(values)
            let url = directory.appendingPathComponent(historyKey + ".json")
            do {
                let saved = try JSONDecoder().decode([Message].self, from: Data(contentsOf: url))
                messages = Array(saved.suffix(100))
                // A previous process can never receive its outstanding BLE callback.
                for i in messages.indices where messages[i].delivery == "Sending to handheld…" {
                    messages[i].delivery = "Delivery unknown"
                }
            } catch CocoaError.fileReadNoSuchFile {
                // First use of this receiver and channel.
            }
            file = url
        } catch {
            // Never replace an unreadable archive with an empty conversation.
            storageIssue = true
        }
    }

    static func eraseHistory() throws {
        let directory = try folder()
        guard FileManager.default.fileExists(atPath: directory.path) else { return }
        for item in try FileManager.default.contentsOfDirectory(at: directory, includingPropertiesForKeys: nil)
            where item.pathExtension == "json" {
            try FileManager.default.removeItem(at: item)
        }
    }

    mutating func clear() {
        messages.removeAll()
        pendingSave = false
        storageIssue = file == nil
    }

    private(set) var pendingSave = false
    mutating func flush() {
        if pendingSave { save() }
    }

    private mutating func save() {
        pendingSave = true
        guard UIApplication.shared.isProtectedDataAvailable else { return }
        guard let file else { storageIssue = true; return }
        do {
            try JSONEncoder().encode(messages).write(to: file, options: [.atomic, .completeFileProtection])
            pendingSave = false
            storageIssue = false
        } catch {
            storageIssue = true
        }
    }

    mutating func markRead() {
        guard unread > 0 else { return }
        for i in messages.indices { messages[i].unread = false }
        save()
    }

    mutating func receive(_ text: String, sender: UInt32, packet: UInt32,
                          received: UInt32?, duringSetup: Bool) -> Bool {
        // Missing IDs cannot safely distinguish a replay from a repeated message.
        guard packet == 0 || !messages.contains(where: {
            $0.sender == sender && $0.packet == packet && $0.delivery == nil
        }) else { return false }
        let now = Date()
        var message = Message(date: now, sender: sender, packet: packet, text: text,
                              unread: true, duringSetup: duringSetup)
        // Reject unset clocks, pre-Meshtastic dates and excessive forward skew.
        if let received, received >= 1_577_836_800,
           TimeInterval(received) <= now.timeIntervalSince1970 + 300 {
            message.date = Date(timeIntervalSince1970: TimeInterval(received))
            message.radioTime = true
        }
        append(message)
        return true
    }

    mutating func append(_ message: Message) {
        messages.append(message)
        if messages.count > 100 { messages.removeFirst() }
        save()
    }

    mutating func finish(_ id: UUID, status: String) {
        if let index = messages.firstIndex(where: { $0.id == id }) {
            messages[index].delivery = status
            save()
        }
    }
}
