import Foundation

// Only immutable values cross the snapshot boundary. Never re-resolve an element by index.
enum TrackingField: Equatable {
    case text(String)
    case button(String)
}

struct HandheldPeer: Equatable {
    let bluetooth: String
    let id: String

    static func section(_ fields: [TrackingField]) -> ArraySlice<TrackingField>? {
        let headers = fields.indices.filter {
            if case let .text(label) = fields[$0] { return label.lowercased() == "handheld receiver" }
            return false
        }
        guard headers.count == 1, let start = headers.first,
              let end = fields[(start + 1)...].firstIndex(of: .button("Reset receivers…"))
        else { return nil }
        return fields[(start + 1)..<end]
    }

    static func read(_ fields: [TrackingField]) -> HandheldPeer? {
        guard let rows = section(fields), rows.first == .text("Connected"),
              !rows.contains(.button("Cancel")), !rows.contains(.text("Disconnected")),
              rows.filter({ $0 == .button("Disconnect") }).count == 1,
              let end = rows.firstIndex(of: .button("Disconnect")) else { return nil }
        let identifiers = rows[..<end].indices.filter {
            if case let .text(value) = rows[$0] { return value.hasPrefix("Bluetooth ID • ") }
            return false
        }
        guard identifiers.count == 1, let start = identifiers.first,
              case let .text(bluetooth) = rows[start],
              bluetooth.range(of: "^Bluetooth ID • [0-9a-fA-F]{8}$", options: .regularExpression) != nil,
              start + 2 == end, case let .text(id) = rows[start + 1],
              id.range(of: "^![0-9a-f]{8}$", options: .regularExpression) != nil,
              id != "!00000000", id != "!ffffffff" else { return nil }
        return HandheldPeer(bluetooth: bluetooth, id: id)
    }

    static func stable(_ before: [TrackingField], _ after: [TrackingField]) -> HandheldPeer? {
        guard let peer = read(before), peer == read(after) else { return nil }
        return peer
    }
}

// A SwiftUI Toggle can expose both a switch wrapper and its nested control.
// Accept one enabled switch only, with at most one agreeing nested representation.
func expandedStatus(_ fields: [String]) -> Bool {
    let states = fields.filter { $0.hasPrefix("toggle:") }
    return states == ["toggle:1"] || states == ["toggle:1", "toggle:nested:1"]
}

#if os(iOS)
import XCTest
import CryptoKit

final class Handheld: XCTestCase {
    // Only the disposable test plan opts in. Never launch the app or change profiles.
    private func selectTab(_ name: String, in app: XCUIApplication) throws {
        guard ProcessInfo.processInfo.environment["HIL_AUTO_TABS"] == "1" else { return }
        guard app.state == .runningForeground, app.tabBars.count == 1 else {
            throw XCTSkip("Foreground tab bar unavailable")
        }
        let buttons = app.tabBars.element.buttons.matching(identifier: name)
        guard buttons.count == 1, buttons.element.isHittable, buttons.element.isEnabled else {
            throw XCTSkip("Tab unavailable")
        }
        if !buttons.element.isSelected { buttons.element.tap() }
        guard app.state == .runningForeground, buttons.count == 1, buttons.element.isSelected else {
            throw XCTSkip("Tab selection unconfirmed")
        }
    }

    func testLivePeer() throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "com.dcotz.DogTracking")
        guard app.state == .runningForeground else { throw XCTSkip("Bring Tracking to foreground") }
        try selectTab("Tracking", in: app)
        let peer = try stablePeer(app)
        let digest = SHA256.hash(data: Data(peer.id.utf8)).map { String(format: "%02x", $0) }.joined()
        print("H02_LIVE_" + digest)
    }
}

extension Handheld {
    // Read one accessibility snapshot per sample. Never combine a header from
    // one session with a row from a later redraw or a neighbouring profile.
    private func statusFields(_ screen: XCUIElementSnapshot, stamp: String, lifecycle: Bool = false) -> [String] {
        var header: [String] = []
        var cells: [[String]] = []
        var status = false
        func visit(_ node: XCUIElementSnapshot, cell: Int?, insideSwitch: Bool = false) {
            var index = cell
            if node.elementType == .cell {
                cells.append([])
                index = cells.count - 1
            }
            if node.elementType == .navigationBar && (node.identifier == "Status" || node.label == "Status") {
                status = true
            }
            if node.elementType == .staticText || node.elementType == .switch {
                let prefix = insideSwitch ? "toggle:nested:" : "toggle:"
                let field = node.elementType == .switch ? prefix + "\(node.value as? String ?? "")" : node.label
                if let index {
                    cells[index].append(field)
                    if let value = node.value as? String, !value.isEmpty { cells[index].append(value) }
                } else { header.append(field) }
            }
            for child in node.children { visit(child, cell: index, insideSwitch: insideSwitch || node.elementType == .switch) }
        }
        visit(screen, cell: nil)
        func ids(_ fields: [String]) -> [String] {
            fields.filter { $0.range(of: "^![0-9a-f]{8}$", options: .regularExpression) != nil }
        }
        func digest(_ value: String) -> String {
            SHA256.hash(data: Data((stamp + value).utf8)).map { String(format: "%02x", $0) }.joined()
        }
        let local = ids(header)
        guard status, local.count == 1, header.filter({ $0 == "Connected" }).count == 1,
              header.contains(where: { $0.hasPrefix("Last GPS fix") }) else { return [] }
        var output: [String] = []
        for fields in cells {
            let sender = ids(fields)
            guard sender.count == 1, expandedStatus(fields) else { continue }
            var values = [stamp, digest(local[0]), digest(sender[0])]
            for kind in ["GPS fix", "Sample"] {
                let isGPS = kind == "GPS fix"
                let title = isGPS ? "Last position" : "Last battery"
                let starts = fields.indices.filter { fields[$0].hasPrefix(title) }
                guard starts.count == 1, let start = starts.first,
                      !isGPS || !fields.contains(where: { $0.contains("No fix") }) else {
                    values.append("-")
                    continue
                }
                let section = fields[start...].prefix { !$0.hasPrefix(isGPS ? "Last battery" : "Last position") }
                let receipts = section.filter { $0.hasPrefix("Phone RX ") }
                let clocks = section.filter { $0.hasPrefix(kind + " ") }
                guard receipts.count == 1, clocks.count == 1,
                      receipts[0].range(of: "^Phone RX [0-9]{1,2}s ago$", options: .regularExpression) != nil,
                      clocks[0].range(of: "^" + kind + " [0-9]{1,2}s ago • Radio RX [0-9]{1,2}s ago$", options: .regularExpression) != nil
                else { values.append("-"); continue }
                var parts = (receipts[0] + " " + clocks[0]).split(separator: " ").filter {
                    $0.first?.isNumber == true
                }.map(String.init)
                if !isGPS {
                    let levels = section.map { $0.replacingOccurrences(of: "Last battery, ", with: "") }
                        .filter { $0.range(of: "^(Powered|[0-9]{1,3}%)$", options: .regularExpression) != nil }
                    guard levels.count == 1 else { values.append("-"); continue }
                    parts.append(digest(levels[0]))
                }
                values.append(parts.joined(separator: ","))
            }
            if lifecycle {
                // Compare the displayed receipt date separately from its changing age.
                guard let senderIndex = fields.firstIndex(of: sender[0]), senderIndex > 0,
                      let index = fields.firstIndex(where: { $0.hasPrefix("Last position") }),
                      let rx = fields[index...].firstIndex(where: { $0.hasPrefix("Phone RX ") })
                else { continue }
                let date = fields[index..<rx].joined(separator: " ")
                guard date != "Last position", !date.contains("Never received") else { continue }
                func fingerprint(_ text: String) -> String {
                    SHA256.hash(data: Data(text.utf8)).map { String(format: "%02x", $0) }.joined()
                }
                values += [fingerprint(fields[senderIndex-1]), fingerprint(date),
                           fields[rx].contains("Saved") ? "saved" : "current"]
            }
            output.append(values.joined(separator: "|"))
        }
        return output
    }

    func testStatus() throws {
        let app = XCUIApplication(bundleIdentifier: "com.dcotz.DogTracking")
        try selectTab("Status", in: app)
        var observed = false
        for index in 0..<20 {
            guard app.state == .runningForeground else { throw XCTSkip("Open Status in foreground") }
            let stamp = String(Int64(Date().timeIntervalSince1970 * 1000))
            let fields = statusFields(try app.snapshot(), stamp: stamp)
            let end = Int64(Date().timeIntervalSince1970 * 1000)
            guard app.state == .runningForeground else { throw XCTSkip("Status no longer foreground") }
            for row in fields {
                print("H03_ROW_\(row)|\(end)")
                observed = true
            }
            if index < 19 { Thread.sleep(forTimeInterval: 3) }
        }
        if !observed { throw XCTSkip("No unambiguous expanded Status row") }
    }
}

extension Handheld {
    // Look up the exact authorised title, never a message preview or a send control.
    private func openChat(_ app: XCUIApplication) throws {
        let env = ProcessInfo.processInfo.environment
        guard env["HIL_ACTION"] == "chat", let title = env["HIL_EXPECTED"] else { return }
        try selectTab("Messages", in: app)
        if app.navigationBars[title].exists { return }
        let cells = app.cells.containing(NSPredicate(format: "label == %@ OR label BEGINSWITH %@", title, title + ", "))
        let links = app.buttons.matching(NSPredicate(format: "label == %@ OR label BEGINSWITH %@", title, title + ", "))
        if links.count == 1, links.element.isHittable { links.element.tap() }
        else if cells.count == 1, cells.element.isHittable { cells.element.tap() }
        else { throw XCTSkip("No unique chat") }
        guard app.navigationBars[title].waitForExistence(timeout: 4) else { throw XCTSkip("Chat not open") }
    }

    func testBenchControl() throws {
        continueAfterFailure = false
        let env = ProcessInfo.processInfo.environment
        guard env["HIL_AUTO_TABS"] == "1", let action = env["HIL_ACTION"],
              let expected = env["HIL_EXPECTED"], expected.count == 64 else { throw XCTSkip("Not armed") }
        let app = XCUIApplication(bundleIdentifier: "com.dcotz.DogTracking")
        if action == "launch" {
            guard app.state == .notRunning else { throw XCTSkip("Already running") }
            app.launch()
        } else {
            try selectTab("Tracking", in: app)
            let fields = try trackingFields(app)
            guard fields.contains(.button("Start Hiking Mode")), !fields.contains(.button("Stop Hiking Mode")) else {
                throw XCTSkip("Hiking or unavailable")
            }
            if action == "resume" {
                if HandheldPeer.section(fields)?.first == .text("Disconnected") {
                    let retry = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", "Retry • "))
                    guard retry.count == 1, retry.element.isHittable, retry.element.isEnabled else {
                        throw XCTSkip("Saved receiver unavailable")
                    }
                    retry.element.tap()
                }
            } else {
                let peer = try stablePeer(app, first: fields, idle: true)
                let digest = SHA256.hash(data: Data(peer.id.utf8)).map { String(format: "%02x", $0) }.joined()
                guard digest == expected else { throw XCTSkip("Changed peer") }
                if action == "terminate" { app.terminate() }
                else if action == "disconnect" {
                    let button = app.buttons.matching(identifier: "Disconnect")
                    guard button.count == 1, button.element.isHittable, button.element.isEnabled else {
                        throw XCTSkip("Disconnect unavailable")
                    }
                    button.element.tap()
                } else { throw XCTSkip("Unknown action") }
            }
        }
        print("HIL_ACTION_" + action)
    }

    func testChannel() throws {
        let app = XCUIApplication(bundleIdentifier: "com.dcotz.DogTracking")
        guard app.state == .runningForeground else { throw XCTSkip("Open the assigned chat") }
        try openChat(app)
        var titles: [String] = []
        var labels: [String] = []
        func visit(_ node: XCUIElementSnapshot) {
            if node.elementType == .navigationBar { titles.append(node.identifier) }
            if node.elementType == .staticText { labels.append(node.label) }
            for child in node.children { visit(child) }
        }
        visit(try app.snapshot())
        guard app.state == .runningForeground, titles.count == 1, titles[0].hasPrefix("#"),
              labels.filter({ $0 == "Group broadcast • Delivery unconfirmed" }).count == 1
        else { throw XCTSkip("Missing active channel") }
        func digest(_ value: String) -> String {
            SHA256.hash(data: Data(value.utf8)).map { String(format: "%02x", $0) }.joined()
        }
        print("H05_CHAT_" + digest(titles[0]))
        let formatter = DateFormatter()
        formatter.dateStyle = .medium
        formatter.timeStyle = .medium
        for i in labels.indices where labels[i].range(of: "^TEST H05 [A-F0-9]{24}$", options: .regularExpression) != nil {
            let token = digest(labels[i])
            guard i > 0, i + 2 < labels.count, let date = formatter.date(from: labels[i+1]),
                  date.formatted(date: .abbreviated, time: .standard) == labels[i+1] else {
                print("H05_ITEM_" + token + "|unknown")
                continue
            }
            let who = labels[i-1].components(separatedBy: " · ").last ?? ""
            let state = labels[i+2]
            let direction: String
            if labels[i-1] == "You" && state == "Sent to handheld" {
                direction = "sent"
            } else if who.range(of: "^![0-9a-f]{8}$", options: .regularExpression) != nil && state == "Radio receipt" {
                direction = digest(who)
            } else {
                direction = "unknown"
            }
            print("H05_ITEM_\(token)|\(direction)|\(Int(date.timeIntervalSince1970))")
        }
    }
}

extension Handheld {
    func testLifecycleProfile() throws {
        let app = XCUIApplication(bundleIdentifier: "com.dcotz.DogTracking")
        guard app.state == .runningForeground else { throw XCTSkip("Open Status") }
        try selectTab("Status", in: app)
        let stamp = String(Int64(Date().timeIntervalSince1970 * 1000))
        let rows = statusFields(try app.snapshot(), stamp: stamp, lifecycle: true)
        let end = Int64(Date().timeIntervalSince1970 * 1000)
        guard !rows.isEmpty, app.state == .runningForeground else { throw XCTSkip("Need expanded profile") }
        for row in rows { print("H07_ROW_\(row)|\(end)") }
    }

    func testLifecycleTracking() throws {
        let app = XCUIApplication(bundleIdentifier: "com.dcotz.DogTracking")
        guard app.state == .runningForeground else { throw XCTSkip("Open Tracking") }
        try selectTab("Tracking", in: app)
        let fields = try trackingFields(app)
        guard fields.contains(.button("Start Hiking Mode")),
              !fields.contains(.button("Stop Hiking Mode")), !fields.contains(.button("Cancel"))
        else { throw XCTSkip("Show idle Tracking") }
        if let section = HandheldPeer.section(fields), section.first == .text("Disconnected"),
           !fields.contains(.button("Disconnect")), section.contains(.button("Scan for receivers")) {
            print("H06_STATE_offline")
        } else {
            let peer = try stablePeer(app, first: fields, idle: true)
            let id = SHA256.hash(data: Data(peer.id.utf8)).map { String(format: "%02x", $0) }.joined()
            print("H06_STATE_" + id)
        }
    }

    private func trackingFields(_ app: XCUIApplication) throws -> [TrackingField] {
        guard app.state == .runningForeground else { throw XCTSkip("Open Tracking") }
        var fields: [TrackingField] = []
        func visit(_ node: XCUIElementSnapshot) {
            switch node.elementType {
            case .staticText: fields.append(.text(node.label))
            case .button: fields.append(.button(node.label))
            default: break
            }
            for child in node.children { visit(child) }
        }
        visit(try app.snapshot())
        guard app.state == .runningForeground else { throw XCTSkip("Tracking no longer foreground") }
        return fields
    }

    private func stablePeer(_ app: XCUIApplication, first: [TrackingField]? = nil,
                            idle: Bool = false) throws -> HandheldPeer {
        let before = try first ?? trackingFields(app)
        let after = try trackingFields(app)
        guard let peer = HandheldPeer.stable(before, after),
              !idle || (after.contains(.button("Start Hiking Mode")) &&
                        !after.contains(.button("Stop Hiking Mode"))) else {
            throw XCTSkip("Missing, ambiguous or changing handheld identity")
        }
        return peer
    }
}
#endif
