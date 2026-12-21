import SwiftUI
import Combine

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

    @StateObject private var phone = PhoneLocation()
    @Environment(\.scenePhase) private var phase
    private enum Tab: Hashable { case map, tracking, status, messages }
    @State private var tab = Tab.map
    @State private var usePhone = false
    @State private var confirmingReset = false

    private func updateLocation() {
        phone.setActive(phase == .active && usePhone && (tab == .map || tab == .status), compass: tab == .map)
    }

    var body: some View {
        let reference = PositionReference(usePhone: usePhone, phone: phone, radio: radio)
        TabView(selection: $tab) {
            TrackerMap(radio: radio, profiles: profiles, phone: phone, reference: reference, usePhone: $usePhone)
                .tag(Tab.map)
                .tabItem { Label("Map", systemImage: "map") }
            trackerTab.tag(Tab.tracking).tabItem { Label("Tracking", systemImage: "pawprint") }
            TrackerStatus(radio: radio, profiles: profiles, reference: reference)
                .tag(Tab.status)
                .tabItem { Label("Status", systemImage: "list.bullet.rectangle") }
            MessagesView(radio: radio)
                .tag(Tab.messages)
                .tabItem { Label("Messages", systemImage: "bubble.left.and.bubble.right") }
                .badge(radio.chats.reduce(0) { $0 + $1.unread })
        }
        .onChange(of: tab) { _ in updateLocation() }
        .onChange(of: phase) { _ in updateLocation() }
        .onChange(of: usePhone) { _ in updateLocation() }
        .onDisappear { phone.setActive(false, compass: false) }
        .onReceive(Timer.publish(every: 5, on: .main, in: .common).autoconnect()) { _ in
            phone.expireOldFix()
        }
        .onReceive(radio.batteries) { sample in
            profiles.recordBattery(sender: sample.sender, level: sample.level, received: sample.received)
        }
        .onAppear {
            updateLocation()
            if radio.tracker == nil, let id = profiles.selected { radio.select(id) }
        }
        .onChange(of: radio.tracker) { profiles.rememberSelection($0) }
        .onReceive(radio.positions) { reading in
            profiles.record(reading)
        }
    }

    private var trackerTab: some View {
        NavigationStack {
            List {
                Section("Handheld receiver") {
                    Label(radio.status, systemImage: radio.connected ? "checkmark.circle.fill" : "antenna.radiowaves.left.and.right")
                        .foregroundColor(radio.connected ? .green : .secondary)
                    Toggle("Fast connection", isOn: $radio.fastConnection)
                        .disabled(radio.receiverName != nil)
                    if radio.connected {
                        Button("Download node database") { radio.downloadNodes() }
                            .disabled(radio.downloadingNodes || radio.pendingMessage != nil)
                        if let progress = radio.directoryStatus {
                            Text(progress).font(.caption).monospacedDigit()
                        }
                        Text("Loads node names. Live updates may pause and sending is disabled during download.")
                            .font(.caption).foregroundColor(.secondary)
                    } else if radio.receiverName == nil {
                        Text("Skip the node database at startup. You can download names after connecting.")
                            .font(.caption).foregroundColor(.secondary)
                    }
                    if let warning = radio.storageWarning {
                        Text(warning).font(.caption).foregroundColor(.orange)
                    }
                    if let name = radio.receiverName {
                        Text(name)
                        if let identifier = radio.receiverIdentifier {
                            Text("Bluetooth ID • \(identifier)").font(.caption).monospaced()
                        }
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
                    Button("Reset receivers…", role: .destructive) {
                        confirmingReset = true
                    }
                    .confirmationDialog("Reset receivers?", isPresented: $confirmingReset,
                                        titleVisibility: .visible) {
                        Button("Reset receivers", role: .destructive) { radio.resetReceivers() }
                        Button("Cancel", role: .cancel) {}
                    } message: {
                        Text("Disconnect the handheld and clear the saved receiver and scan results. Profiles, saved positions, offline maps and iPhone Bluetooth pairings stay unchanged.")
                    }
                }

                ProfileControls(radio: radio, profiles: profiles)

                Section("Last position") {
                    if let profile = profiles.profile(for: radio.tracker) {
                        Label(profile.name, systemImage: profile.kind.symbol)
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
                        Text("Select a saved profile above")
                    } else {
                        Text(radio.noFix ? "No fix • Missing or invalid coordinates" : "Waiting for a position")
                    }
                }
            }
            .navigationTitle("Dog Tracking")
        }
    }
}
