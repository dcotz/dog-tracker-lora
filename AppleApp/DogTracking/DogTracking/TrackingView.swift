import SwiftUI

/// Both tabs use elapsed whole units since receipt, independently of the stale threshold.
enum PositionAge {
    static func label(_ seconds: Int) -> String {
        seconds < 60 ? "\(seconds) s" : "\(seconds / 60) min"
    }
}

/// Foreground only. The receiver owns the single launch reconnect attempt.
struct TrackingView: View {
    @StateObject private var radio = MeshReceiver()
    @StateObject private var profiles = TrackerProfiles()

    var body: some View {
        TabView {
            trackerTab.tabItem { Label("Tracking", systemImage: "pawprint") }
            TrackerMap(radio: radio, profiles: profiles)
                .tabItem { Label("Map", systemImage: "map") }
        }
        // Keep saving reports while the map is visible.
        .onAppear {
            if radio.tracker == nil, let id = profiles.selected { radio.select(id) }
        }
        .onChange(of: radio.tracker) { profiles.rememberSelection($0) }
        .onReceive(radio.$reading) { reading in
            if let reading { profiles.record(reading) }
        }
    }

    private var trackerTab: some View {
        NavigationStack {
            List {
                Section("Handheld receiver") {
                    Label(radio.status, systemImage: radio.connected ? "checkmark.circle.fill" : "antenna.radiowaves.left.and.right")
                        .foregroundColor(radio.connected ? .green : .secondary)
                    if let warning = radio.storageWarning {
                        Text(warning).font(.caption).foregroundColor(.orange)
                    }
                    if let name = radio.receiverName {
                        Text(name)
                        if let id = radio.localID { Text(TrackerProfile.label(id)).monospaced() }
                        Button(radio.connected ? "Disconnect" : "Cancel", role: .destructive) {
                            radio.disconnect()
                        }
                    } else {
                        if let saved = radio.savedReceiver, !radio.scanning {
                            Button("Retry • \(saved.name) · \(saved.id.uuidString.prefix(8))") {
                                radio.retryReceiver()
                            }
                            .disabled(!radio.bluetoothReady)
                        }
                        Button(radio.scanning ? "Stop scan" : "Scan for receivers") {
                            if radio.scanning { radio.stopScan() } else { radio.scan() }
                        }
                        .disabled(!radio.bluetoothReady)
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

                ProfileControls(radio: radio, profiles: profiles)

                Section("Last position") {
                    if let profile = profiles.profile(for: radio.tracker) {
                        Label(profile.name, systemImage: "pawprint.fill")
                            .foregroundColor(profile.tint.color)
                    }
                    if let reading = radio.reading ?? profiles.profile(for: radio.tracker)?.last {
                        TimelineView(.periodic(from: .now, by: 1)) { context in
                            let age = max(0, Int(context.date.timeIntervalSince(reading.received)))
                            VStack(alignment: .leading, spacing: 10) {
                                if !radio.connected {
                                    Text("Disconnected • Last known position").foregroundColor(.red)
                                } else if radio.noFix {
                                    Text("No fix • Last known position").foregroundColor(.orange)
                                } else if radio.reading == nil {
                                    Text("Saved position • Waiting for a new report").foregroundColor(.secondary)
                                } else if age < 90 {
                                    Text("Recent position").foregroundColor(.green)
                                }
                                if age >= 90 { Text("Stale • No recent position").foregroundColor(.orange) }
                                Text(reading.received.formatted(date: .abbreviated, time: .standard))
                                    .font(.subheadline)
                                Text("Received \(PositionAge.label(age)) ago").monospacedDigit()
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
