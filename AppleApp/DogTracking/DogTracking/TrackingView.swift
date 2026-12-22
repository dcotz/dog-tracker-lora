import SwiftUI
import Combine

/// Foreground only. The receiver owns the single launch reconnect attempt.
struct TrackingView: View {
    @StateObject private var radio = MeshReceiver()
    @StateObject private var profiles = TrackerProfiles()

    @StateObject private var phone = PhoneLocation()
    @Environment(\.scenePhase) private var phase
    private enum Tab: Hashable { case map, compass, tracking, status, messages }
    @State private var tab = Tab.map
    private var usePhone: Bool { radio.usePhone }
    @State private var requestedPhone = false
    @State private var sourceSession = UUID()
    @State private var confirmSource = false
    @State private var confirmingReset = false

    private func updateLocation() {
        // True north needs a phone fix even when the handheld supplies the origin.
        let needsFix = tab == .compass || (usePhone && (radio.connected || tab == .map || tab == .status))
        phone.setActive(phase == .active && needsFix, compass: tab == .map || tab == .compass,
                        continuousHeading: tab == .compass)
    }

    var body: some View {
        let reference = PositionReference(usePhone: usePhone, phone: phone, radio: radio)
        TabView(selection: $tab) {
            TrackerMap(radio: radio, profiles: profiles, phone: phone, reference: reference, usePhone: usePhone)
                .tag(Tab.map)
                .tabItem { Label("Map", systemImage: "map") }
            TrackerCompass(radio: radio, profiles: profiles, phone: phone, reference: reference)
                .tag(Tab.compass)
                .tabItem { Label("Compass", systemImage: "location.north.circle") }
            trackerTab.tag(Tab.tracking).tabItem { Label("Tracking", systemImage: "pawprint") }
            TrackerStatus(radio: radio, profiles: profiles, reference: reference)
                .tag(Tab.status)
                .tabItem { Label("Status", systemImage: "list.bullet.rectangle") }
            MessagesView(radio: radio)
                .environmentObject(phone)
                .tag(Tab.messages)
                .tabItem { Label("Messages", systemImage: "bubble.left.and.bubble.right") }
                .badge(radio.chats.reduce(0) { $0 + $1.unread })
        }
        .onChange(of: radio.connected) { _ in updateLocation() }
        .onChange(of: tab) { _ in updateLocation() }
        .onChange(of: phase) { _ in updateLocation() }
        .onChange(of: usePhone) { _ in updateLocation() }
        .onDisappear { phone.setActive(false, compass: false) }
        .onReceive(Timer.publish(every: 5, on: .main, in: .common).autoconnect()) { _ in
            phone.expireOldFix()
            if phase == .active { radio.supplyPhoneFix(phone.fix.flatMap(SharedFix.init)) }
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
                        Text("GPS source").font(.subheadline.bold())
                        Picker("GPS source", selection: Binding(
                            get: { usePhone },
                            set: { value in
                                requestedPhone = value
                                sourceSession = radio.chatSession
                                confirmSource = true
                            }
                        )) {
                            Text("Receiver GPS").tag(false)
                            Text("iPhone GPS").tag(true)
                        }
                        .pickerStyle(.segmented)
                        .disabled(!radio.canChangeGPS)
                        if radio.needsRestore {
                            Button("Restore onboard GPS") {
                                requestedPhone = false
                                sourceSession = radio.chatSession
                                confirmSource = true
                            }.disabled(!radio.canChangeGPS)
                        }
                        Text(radio.gpsStatus).font(.caption)
                        if usePhone { Text(phone.status).font(.caption) }
                        Button("Download node database") { radio.downloadNodes() }
                            .disabled(radio.downloadingNodes || radio.pendingMessage != nil || radio.gpsBusy)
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
                        Text("Disconnect the handheld and clear the saved receiver and scan results. This stops phone sharing but does not re-enable onboard GPS. Profiles, maps and Bluetooth pairings remain.")
                    }
                }

                ProfileControls(radio: radio, profiles: profiles)
            }
            .navigationTitle("Dog Tracking")
            .confirmationDialog("Change GPS source?", isPresented: $confirmSource, titleVisibility: .visible) {
                Button(requestedPhone ? "Use iPhone and share location" : "Use receiver GPS") {
                    radio.chooseGPS(phone: requestedPhone, session: sourceSession)
                }
                Button("Cancel", role: .cancel) {}
            } message: {
                Text(requestedPhone
                     ? "While the app is active, this handheld will receive your location and may broadcast it on its configured mesh channels. Sharing resumes on reconnect. Onboard GPS stays disabled even after disconnect. If the radio reboots, tap Retry when ready."
                     : "Stop phone updates and restore GPS if this app disabled it. After a reboot, tap Retry. A radio without GPS may have no fix.")
            }
        }
    }
}
