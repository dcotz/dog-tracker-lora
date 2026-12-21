import Foundation

/// A slot is meaningful only within one handheld session. Fresh UUIDs prevent an
/// open composer from sending to a reused slot after reconnect or reconfiguration.
struct ChannelChat: Identifiable {
    struct Message: Identifiable {
        let id = UUID()
        let date = Date()
        let sender: UInt32
        let packet: UInt32
        let text: String
        var delivery: String?
    }

    let id = UUID()
    let slot: UInt32
    let name: String
    var title: String { "#\(slot) · \(name)" }
    private(set) var messages: [Message] = []
    var unread = 0

    init(slot: UInt32, name: String) {
        self.slot = slot
        self.name = name
    }

    mutating func receive(_ text: String, sender: UInt32, packet: UInt32) {
        guard packet == 0 || !messages.contains(where: {
            $0.sender == sender && $0.packet == packet
        }) else { return }
        append(Message(sender: sender, packet: packet, text: text))
        unread = min(unread + 1, messages.count)
    }

    mutating func append(_ message: Message) {
        messages.append(message)
        if messages.count > 100 { messages.removeFirst() }
    }

    mutating func finish(_ id: UUID, status: String) {
        if let index = messages.firstIndex(where: { $0.id == id }) {
            messages[index].delivery = status
        }
    }
}
