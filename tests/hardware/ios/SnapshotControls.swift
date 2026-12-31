// Standalone macOS control. Not part of the iOS runner target.
import Foundation

@main
struct SnapshotControls {
    static func main() {
        typealias F = TrackingField
        let valid: [F] = [.text("HANDHELD RECEIVER"), .text("Connected"), .text("Saved name"),
                          .text("Bluetooth ID • ABCDEF12"), .text("!00000013"),
                          .button("Disconnect"), .button("Reset receivers…")]
        let redraw = Array(repeating: F.text("changing age"), count: 157) + valid + [.text("!00000014")]
        precondition(HandheldPeer.stable(valid, redraw)?.id == "!00000013")
        let invalid: [[F]] = [
            [], Array(valid.dropLast()), valid + valid,
            Array(valid.prefix(4)) + [.text("!00000014")] + valid.suffix(3),
            Array(valid.prefix(4)) + valid.suffix(2) + [.text("!00000013")],
            Array(valid.prefix(3)) + [.text("Bluetooth ID • ABCDEF12")] + valid.suffix(4)
        ]
        for fields in invalid { precondition(HandheldPeer.stable(fields, fields) == nil) }
        let changes: [(Int, F)] = [
            (1, .text("Disconnected")), (3, .text("Bluetooth ID • 12345678")),
            (4, .text("!00000014")), (4, .text("!00000000")), (4, .text("!ffffffff")),
            (4, .button("!00000013")), (5, .text("Disconnect")), (5, .button("Cancel"))
        ]
        for (index, replacement) in changes {
            var changed = valid
            changed[index] = replacement
            precondition(HandheldPeer.stable(valid, changed) == nil)
        }
        precondition(expandedStatus(["toggle:1"]))
        precondition(expandedStatus(["toggle:1", "toggle:nested:1"]))
        precondition(!expandedStatus(["toggle:1", "toggle:1"]))
        precondition(!expandedStatus(["toggle:1", "toggle:nested:0"]))
        precondition(!expandedStatus(["toggle:0", "toggle:nested:1"]))
        precondition(!expandedStatus([]))
        print("21 snapshot controls passed")
    }
}
