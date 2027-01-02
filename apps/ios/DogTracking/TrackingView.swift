import SwiftUI
import Combine

/// The user must explicitly start each hike from the foreground. The receiver owns the single launch reconnect attempt.
struct TrackingView: View {
    @StateObject private var radio = MeshReceiver()
    @StateObject private var profiles = TrackerProfiles()

    @StateObject private var phone = PhoneLocation()
    @Environment(\.scenePhase) private var phase
    private enum Tab: String, Hashable { case map, compass, tracking, status, messages }
    @ObservedObject private var alerts = HikingAlerts.shared
    @State private var chatPath: [UUID] = []
    @State private var tab = Tab.map
    private var usePhone: Bool { radio.usePhone }
    @State private var requestedPhone = false
    @State private var sourceSession = UUID()
    @State private var confirmSource = false
    @State private var confirmingReset = false

    private func flushReadings() {
        profiles.flush()
        radio.flushChats()
    }

    private func updateLocation() {
        // True north needs a phone fix even when the handheld supplies the origin.
        let needsFix = tab == .compass || (usePhone && (radio.connected || tab == .map || tab == .status))
        let backgroundGPS = radio.hiking && (radio.connected || radio.recovery != nil) && usePhone
        let foreground = phase == .active
        phone.setActive(backgroundGPS || (foreground && needsFix),
                        compass: foreground && (tab == .map || tab == .compass),
                        continuousHeading: foreground && tab == .compass, hiking: backgroundGPS)
        radio.setBackgrounded(phase == .background)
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
            MessagesView(radio: radio, path: $chatPath)
                .environmentObject(profiles)
                .environmentObject(phone)
                .tag(Tab.messages)
                .tabItem { Label("Messages", systemImage: "bubble.left.and.bubble.right") }
                .badge(radio.chats.reduce(0) { $0 + $1.unread })
        }
        .onOpenURL(perform: navigate)
        .onChange(of: radio.hiking) { _ in updateLocation() }
        .onReceive(NotificationCenter.default.publisher(for: UIApplication.protectedDataDidBecomeAvailableNotification)) { _ in
            flushReadings()
        }
        .onChange(of: alerts.openTracking) { _ in openAlert() }
        .onChange(of: alerts.destination) { _ in openAlert() }
        .onChange(of: radio.connected) { connected in
            if connected { openAlert() } else { chatPath = [] }
            updateLocation()
        }
        .onChange(of: tab) { _ in updateLocation() }
        .onChange(of: phase) { state in
            if state == .active {
                alerts.refresh()
                flushReadings()
            }
            updateLocation()
        }
        .onChange(of: usePhone) { _ in updateLocation() }
        .onDisappear {
            radio.stopHike()
            phone.setActive(false, compass: false)
        }
        .onReceive(Timer.publish(every: 5, on: .main, in: .common).autoconnect()) { _ in
            phone.expireOldFix()
            if phase == .active { radio.supplyPhoneFix(phone.fix.flatMap(SharedFix.init)) }
        }
        .onReceive(radio.batteries) { sample in
            profiles.recordBattery(sender: sample.sender, level: sample.level,
                                   received: sample.received, timing: sample.timing)
        }
        .onAppear {
            alerts.refresh()
            openAlert()
            radio.savedTiming = { [weak profiles] id in profiles?.profile(for: id)?.last?.timing }
            radio.alertSenderLabel = { [weak profiles] node, shortName in
                profiles?.chatLabel(for: node, shortName: shortName)
            }
            radio.endBackgroundLocation = { [weak phone] in
                phone?.setActive(false, compass: false)
            }
            phone.hikingFix = { [weak radio] fix in
                guard let radio, radio.hiking else { return }
                radio.supplyPhoneFix(fix)
            }
            phone.hikingFailure = { [weak radio] in
                radio?.stopHike("Hiking ended • Check location permission and start again.")
            }
            updateLocation()
            if radio.tracker == nil, let id = profiles.selected { radio.select(id) }
        }
        .onChange(of: radio.tracker) { profiles.rememberSelection($0) }
        .onReceive(radio.positions) { reading in
            profiles.record(reading)
        }
    }

    private func navigate(to url: URL) {
        guard url.scheme?.lowercased() == "dogtracking" else { return }
        switch url.host?.lowercased() {
        case "tab":
            guard let name = url.pathComponents.dropFirst().first?.lowercased(),
                  let destination = Tab(rawValue: name) else { return }
            chatPath = []
            tab = destination
        case "connect":
            let receiver = URLComponents(url: url, resolvingAgainstBaseURL: false)?
                .queryItems?.first(where: { $0.name == "receiver" })?.value ?? ""
            chatPath = []
            tab = .tracking
            radio.connectToReceiver(matching: receiver)
        case "scan":
            let requestID = URLComponents(url: url, resolvingAgainstBaseURL: false)?
                .queryItems?.first(where: { $0.name == "request" })?.value ?? ""
            chatPath = []
            tab = .tracking
            radio.scanForSelection(requestID: requestID)
        case "disconnect":
            chatPath = []
            tab = .tracking
            radio.disconnect()
        #if DEBUG
        case "nodes", "hide", "show", "profiles", "chat":
            handleNodeRequest(url)
        #endif
        case "connection-status":
            let requestID = URLComponents(url: url, resolvingAgainstBaseURL: false)?
                .queryItems?.first(where: { $0.name == "request" })?.value ?? ""
            radio.exportConnectionStatus(requestID: requestID)
        default:
            return
        }
    }

    #if DEBUG
    @State private var addedProfiles: Set<UInt32> = []

    private func profileRequest(_ url: URL, result: inout [String: Any]) {
        let ids: ClosedRange<UInt32> = 0x1234abcd...0x1234abcf
        let parts = url.pathComponents
        guard parts.count >= 2 else { return }
        if parts[1] != "list" {
            guard parts.count == 6, let id = TrackerProfile.parse(parts[2]), ids.contains(id),
                  let kind = TrackerProfile.Kind(rawValue: parts[3]), !parts[4].isEmpty,
                  let tint = TrackerProfile.Tint(rawValue: parts[5]) else { return }
            let entry = TrackerProfile(id: id, name: parts[4], tint: tint, category: kind)
            switch parts[1] {
            case "add":
                guard radio.connected, id != radio.localID else { return }
                let existed = profiles.profile(for: id) != nil
                if profiles.save(entry, replacing: nil, live: radio.reading, select: false) {
                    addedProfiles.insert(id)
                    result["result"] = "saved"
                } else if existed {
                    result["result"] = "duplicate"
                }
            case "remove":
                if let current = profiles.profile(for: id) {
                    guard addedProfiles.contains(id), current.kind == kind, current.tint == tint,
                          current.name == entry.name, profiles.remove(id) else { return }
                    addedProfiles.remove(id)
                    result["result"] = "removed"
                } else {
                    result["result"] = "absent"
                }
            default: return
            }
        }
        result["ids"] = profiles.items.map(\.id)
        result["profiles"] = profiles.items.filter { ids.contains($0.id) }.map {
            "\(String($0.id, radix: 16))/\($0.kind.rawValue)/\($0.name)/\($0.tint.rawValue)"
        }
    }

    @State private var chatProbe: (id: UUID, station: UInt32, prior: Set<UUID>, expected: String)?

    private func chatRequest(_ url: URL, result: inout [String: Any]) {
        guard radio.connected, let local = radio.localID,
              let chat = radio.chats.first(where: { $0.slot == 1 }) else { return }
        let parts = url.pathComponents
        guard parts.count >= 2 else { return }
        if parts[1] == "open" {
            chatPath = [chat.id]
            chatProbe = nil
        }
        guard chatPath.last == chat.id else { return }
        result["channel"] = chat.name
        result["local"] = local
        let timestamp = #"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}[.][0-9]{3}Z$"#
        if parts[1] == "arm", parts.count == 4, let station = TrackerProfile.parse(parts[2]),
           parts[3].range(of: timestamp, options: .regularExpression) != nil {
            let expected = "Test Message for base station to [iOS] [\(parts[3])]"
            result["expected"] = expected
            chatProbe = (chat.id, station, Set(chat.messages.map(\.id)), expected)
        } else if let probe = chatProbe, probe.id == chat.id,
                  let incoming = chat.messages.last(where: {
                      $0.sender == probe.station && !probe.prior.contains($0.id) &&
                      $0.text == probe.expected
                  }) {
            result["received"] = incoming.text
            if parts[1] == "reply", parts.count == 3,
               parts[2].range(of: timestamp, options: .regularExpression) != nil {
                chatProbe = nil
                let reply = "Test Message from [iOS] to base station [\(parts[2])]"
                result["submitted"] = radio.sendText(reply, to: chat.id) == nil
            }
        }
    }

    private func handleNodeRequest(_ url: URL) {
        guard let request = URLComponents(url: url, resolvingAgainstBaseURL: false)?
            .queryItems?.first(where: { $0.name == "request" })?.value,
              UUID(uuidString: request) != nil else { return }
        var result: [String: Any] = ["requestID": request]
        if radio.hiking || radio.recovery != nil {
            result["unsafe"] = true
        } else if url.host == "chat", tab == .messages {
            chatRequest(url, result: &result)
        } else if url.host == "profiles", tab == .tracking {
            profileRequest(url, result: &result)
        } else if url.host == "nodes", tab == .map, let markers = TrackerMap.drawnNodeIDs {
            result["configured"] = profiles.items.map(\.id)
            result["markers"] = markers
        } else if tab == .status, let id = UInt32(url.lastPathComponent),
                  url.host == "show" || url.host == "hide" {
            TrackerStatus.visibilityBinding(profiles, id: id).wrappedValue = url.host == "show"
            result["shown"] = profiles.profile(for: id)?.shownOnMap
        }
        do {
            let directory = try FileManager.default.url(for: .applicationSupportDirectory,
                in: .userDomainMask, appropriateFor: nil, create: true)
            try JSONSerialization.data(withJSONObject: result)
                .write(to: directory.appendingPathComponent("receiver-nodes.json"), options: .atomic)
        } catch {
            print("Node request failed: \(error)")
        }
    }
    #endif

    private func openAlert() {
        if alerts.openTracking {
            alerts.openTracking = false
            tab = .tracking
            return
        }
        guard let key = alerts.destination else { return }
        tab = .messages
        // Cold launch may still be reconnecting. Never route by slot alone.
        guard radio.connected else { return }
        alerts.destination = nil
        chatPath = radio.chats.first(where: { $0.historyKey == key }).map { [$0.id] } ?? []
    }

    private var hikingSection: some View {
        Section {
            if let start = radio.hikeStart {
                TimelineView(.periodic(from: .now, by: 1)) { tick in
                    let health = HikingHealth(radio: radio, phoneFix: phone.fix?.timestamp, now: tick.date)
                    VStack(alignment: .leading, spacing: 5) {
                        HStack {
                            Label(health.title, systemImage: health.degraded ? "exclamationmark.triangle" : "figure.hiking")
                                .bold().foregroundColor(health.degraded ? .orange : .primary)
                            Spacer()
                            Text(start, style: .timer).monospacedDigit().multilineTextAlignment(.trailing)
                        }
                        Text(health.detail).font(.caption).monospacedDigit()
                    }
                }
                Text((radio.receiverName ?? "Handheld") + (usePhone ? " • iPhone GPS" : " • Receiver GPS"))
                if usePhone {
                    Text(phone.status).font(.caption)
                    Text(radio.gpsStatus).font(.caption)
                }
                Button("Stop Hiking Mode", role: .destructive) {
                    radio.stopHike()
                    updateLocation()
                }
            } else {
                if let notice = radio.hikeNotice {
                    Text(notice).foregroundColor(.orange)
                } else {
                    Text(radio.connected ? "Inactive" : "Disconnected").foregroundColor(.secondary)
                }
                Button {
                    guard phase == .active, radio.canStartHike else { return }
                    if usePhone {
                        guard let fix = phone.fix.flatMap(SharedFix.init), fix.recent else { return }
                    }
                    radio.startHike()
                    updateLocation()
                } label: {
                    Label("Start Hiking Mode", systemImage: "figure.hiking")
                }
                .disabled(!radio.canStartHike || (usePhone && phone.fix == nil))
            }
            NavigationLink("Connection history") { HikeHistoryView(history: radio.history) }
            Toggle("Hiking alerts", isOn: Binding(
                get: { alerts.enabled }, set: alerts.setEnabled
            ))
            .disabled(alerts.requesting)
            .onChange(of: alerts.enabled) { enabled in
                if enabled, let recovery = radio.recovery {
                    alerts.interruption(after: max(1, 60 + recovery.since.timeIntervalSinceNow))
                }
            }
            if let decision = alerts.lastDecision {
                Text("Last hiking text • \(decision)")
                    .font(.caption).foregroundColor(.secondary)
            }
            if alerts.blocked {
                Link("Allow notifications in Settings", destination: URL(string: UIApplication.openSettingsURLString)!)
            }
            if let issue = alerts.issue { Text(issue).foregroundColor(.orange) }
            Text("Show background channel texts and warn after 60 seconds without the handheld, or sooner if recovery fails. Check iOS preview settings.")
                .font(.caption).foregroundColor(.secondary)
        } header: {
            Text("Hiking Mode")
        } footer: {
            if radio.recovery != nil {
                Text("Waiting for the same handheld. Stop Hiking Mode cancels recovery. No phone fixes are sent while disconnected.")
            } else if !radio.connected {
                Text("Connect a handheld before starting a hike.")
            } else if usePhone {
                Text("While locked, keep Bluetooth and iPhone location active for mesh sharing. Stop returns to foreground sharing. Switch to Receiver GPS to stop supplying phone fixes.")
            } else {
                Text("While locked, listen for handheld updates over Bluetooth. The hike uses no background phone GPS.")
            }
        }
    }

    private var trackerTab: some View {
        NavigationStack {
            List {
                hikingSection
                Section("Handheld receiver") {
                    Label(radio.status, systemImage: radio.connected ? "checkmark.circle.fill" : "antenna.radiowaves.left.and.right")
                        .foregroundColor(radio.connected ? .green : .secondary)
                    Toggle("Fast connection", isOn: $radio.fastConnection)
                        .disabled(radio.receiverName != nil || radio.recovery != nil)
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
                        .disabled(radio.hiking || !radio.canChangeGPS)
                        if radio.needsRestore {
                            Button("Restore onboard GPS") {
                                requestedPhone = false
                                sourceSession = radio.chatSession
                                confirmSource = true
                            }.disabled(radio.hiking || !radio.canChangeGPS)
                        }
                        Text(radio.gpsStatus).font(.caption)
                        if usePhone { Text(phone.status).font(.caption) }
                        Button("Download node database") { radio.downloadNodes() }
                            .disabled(radio.hiking || radio.downloadingNodes || radio.pendingMessage != nil || radio.gpsBusy)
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
                    } else if radio.recovery == nil {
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
                     ? "While the app is active or Hiking Mode is running, this handheld will receive your location and may broadcast it on its configured mesh channels. Sharing resumes on reconnect. Onboard GPS stays disabled even after disconnect. If the radio reboots, tap Retry when ready."
                     : "Stop phone updates and restore GPS if this app disabled it. After a reboot, tap Retry. A radio without GPS may have no fix.")
            }
        }
    }
}

private struct HikeHistoryView: View {
    @ObservedObject var history: HikeHistory

    var body: some View {
        List {
            Text("Newest first • UTC • Up to 80 events on this iPhone")
            if history.failed { Text("History storage unavailable").foregroundColor(.orange) }
            ForEach(Array(history.lines.enumerated()), id: \.offset) { entry in
                Text(entry.element).font(.caption.monospaced()).textSelection(.enabled)
            }
            Button("Clear connection history", role: .destructive) { history.clear() }
        }
        .navigationTitle("Connection history")
    }
}
