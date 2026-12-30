import XCTest
import CryptoKit

final class Handheld: XCTestCase {
    // The operator opens Tracking. Never launch, activate or tap controls.
    func testLivePeer() throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "com.dcotz.DogTracking")
        guard app.state == .runningForeground else { throw XCTSkip("Bring Tracking to foreground") }
        let elements = app.descendants(matching: .any).allElementsBoundByIndex
        let labels = elements.map { $0.label }
        guard let start = labels.firstIndex(where: { $0.lowercased() == "handheld receiver" }),
              let end = labels[start...].firstIndex(of: "Reset receivers…"),
              let disconnect = (start..<end).first(where: {
                  elements[$0].elementType == .button && labels[$0] == "Disconnect"
              }),
              labels[start..<disconnect].contains("Connected"),
              let bluetooth = labels[start..<disconnect].lastIndex(where: { $0.hasPrefix("Bluetooth ID • ") })
        else { throw XCTSkip("No connected handheld section") }
        let ids = (bluetooth..<disconnect).filter {
            elements[$0].elementType == .staticText &&
            labels[$0].range(of: "^![0-9a-f]{8}$", options: .regularExpression) != nil
        }
        guard ids.count == 1, let i = ids.first, app.state == .runningForeground,
              elements[i].label == labels[i], elements[disconnect].label == "Disconnect" else {
            throw XCTSkip("Missing, ambiguous or changing receiver identity")
        }
        let digest = SHA256.hash(data: Data(labels[i].utf8)).map { String(format: "%02x", $0) }.joined()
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
        func visit(_ node: XCUIElementSnapshot, cell: Int?) {
            var index = cell
            if node.elementType == .cell {
                cells.append([])
                index = cells.count - 1
            }
            if node.elementType == .navigationBar && (node.identifier == "Status" || node.label == "Status") {
                status = true
            }
            if node.elementType == .staticText || node.elementType == .switch {
                let field = node.elementType == .switch ? "toggle:\(node.value as? String ?? "")" : node.label
                if let index {
                    cells[index].append(field)
                    if let value = node.value as? String, !value.isEmpty { cells[index].append(value) }
                } else { header.append(field) }
            }
            for child in node.children { visit(child, cell: index) }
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
            guard sender.count == 1, fields.filter({ $0.hasPrefix("toggle:") }) == ["toggle:1"] else { continue }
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
    // A single read of the open chat. No app activation, navigation or submission.
    func testChannel() throws {
        let app = XCUIApplication(bundleIdentifier: "com.dcotz.DogTracking")
        guard app.state == .runningForeground else { throw XCTSkip("Open the assigned chat") }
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
        let stamp = String(Int64(Date().timeIntervalSince1970 * 1000))
        let rows = statusFields(try app.snapshot(), stamp: stamp, lifecycle: true)
        let end = Int64(Date().timeIntervalSince1970 * 1000)
        guard !rows.isEmpty, app.state == .runningForeground else { throw XCTSkip("Need expanded profile") }
        for row in rows { print("H07_ROW_\(row)|\(end)") }
    }

    func testLifecycleTracking() throws {
        let app = XCUIApplication(bundleIdentifier: "com.dcotz.DogTracking")
        guard app.state == .runningForeground else { throw XCTSkip("Open Tracking") }
        var labels: [String] = []
        var buttons: [String] = []
        func visit(_ node: XCUIElementSnapshot) {
            if node.elementType == .button { buttons.append(node.label) }
            if node.elementType == .staticText { labels.append(node.label) }
            for child in node.children { visit(child) }
        }
        visit(try app.snapshot())
        guard app.state == .runningForeground, buttons.contains("Start Hiking Mode"),
              !buttons.contains("Stop Hiking Mode"), !buttons.contains("Cancel"),
              let section = labels.firstIndex(where: { $0.lowercased() == "handheld receiver" }),
              labels.indices.contains(section + 1) else { throw XCTSkip("Show idle Tracking") }
        let state = labels[section + 1]
        if state == "Disconnected", !buttons.contains("Disconnect"), buttons.contains("Scan for receivers") {
            print("H06_STATE_offline")
        } else if state == "Connected", buttons.contains("Disconnect"),
                  let index = labels.firstIndex(where: { $0.hasPrefix("Bluetooth ID • ") }),
                  labels.indices.contains(index + 1),
                  labels[index + 1].range(of: "^![0-9a-f]{8}$", options: .regularExpression) != nil {
            let id = SHA256.hash(data: Data(labels[index + 1].utf8)).map { String(format: "%02x", $0) }.joined()
            print("H06_STATE_" + id)
        } else { throw XCTSkip("Unsettled handheld") }
    }
}
