import SwiftUI

/// Foreground only. All receiver commands are explicit user actions.
struct TrackingView: View {
    @StateObject private var radio = MeshReceiver()
    @State private var entry = ""

    private func label(_ node: UInt32) -> String {
        String(format: "!%08x", node)
    }

    private var candidate: UInt32? {
        var text = entry.trimmingCharacters(in: .whitespacesAndNewlines)
        if text.first == "!" { text.removeFirst() }
        guard text.count == 8, text.allSatisfy({ $0.isHexDigit }),
              let id = UInt32(text, radix: 16), id != 0, id != UInt32.max,
              id != radio.localID else { return nil }
        return id
    }

    var body: some View {
        NavigationStack {
            List {
                Section("Handheld receiver") {
                    Label(radio.status, systemImage: radio.connected ? "checkmark.circle.fill" : "antenna.radiowaves.left.and.right")
                        .foregroundColor(radio.connected ? .green : .secondary)
                    if let name = radio.receiverName {
                        Text(name)
                        if let id = radio.localID { Text(label(id)).monospaced() }
                        Button(radio.connected ? "Disconnect" : "Cancel", role: .destructive) {
                            radio.disconnect()
                        }
                    } else {
                        Button(radio.scanning ? "Stop scan" : "Scan for receivers") {
                            if radio.scanning { radio.stopScan() } else { radio.scan() }
                        }
                        ForEach(radio.devices) { device in
                            Button {
                                radio.connect(device)
                            } label: {
                                VStack(alignment: .leading) {
                                    Text(device.name)
                                    Text("Connect • \(device.id.uuidString.prefix(8))")
                                        .font(.caption)
                                }
                            }
                        }
                    }
                }

                Section {
                    if let selected = radio.tracker {
                        LabeledContent("Tracking", value: label(selected))
                    }
                    TextField("!1234abcd", text: $entry)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .keyboardType(.asciiCapable)
                    Button("Use tracker ID") {
                        if let id = candidate {
                            radio.select(id)
                            entry = ""
                        }
                    }.disabled(candidate == nil)
                    if !radio.senders.isEmpty {
                        Menu("Choose a position sender") {
                            ForEach(radio.senders, id: \.self) { id in
                                Button(label(id)) {
                                    radio.select(id)
                                    entry = ""
                                }
                            }
                        }
                    }
                } header: {
                    Text("Tracker")
                } footer: {
                    Text("Enter eight hexadecimal digits or choose a sender heard since connection. Wait for its next report.")
                }

                Section("Last position") {
                    if let reading = radio.reading {
                        TimelineView(.periodic(from: .now, by: 1)) { context in
                            let age = max(0, Int(context.date.timeIntervalSince(reading.received)))
                            VStack(alignment: .leading, spacing: 10) {
                                if !radio.connected {
                                    Text("Disconnected • Last known position").foregroundColor(.red)
                                } else if radio.noFix {
                                    Text("No fix • Last known position").foregroundColor(.orange)
                                } else if age < 90 {
                                    Text("Recent position").foregroundColor(.green)
                                }
                                if age >= 90 { Text("Stale • No recent position").foregroundColor(.orange) }
                                Text("Received \(age) s ago").monospacedDigit()
                                LabeledContent("Latitude", value: String(format: "%.7f°", reading.point.latitude))
                                LabeledContent("Longitude", value: String(format: "%.7f°", reading.point.longitude))
                            }
                        }
                    } else if !radio.connected {
                        Text("No active receiver connection")
                    } else if radio.tracker == nil {
                        Text("Choose a tracker")
                    } else {
                        Text(radio.noFix ? "No fix • Missing or invalid coordinates" : "Waiting for a position")
                    }
                }
            }
            .navigationTitle("Dog Tracking")
        }
    }
}
