import Foundation
import CoreBluetooth
import Combine

/// One BLE session with optional locked-screen reception. CoreBluetooth delegates and commands run on main.
final class MeshReceiver: NSObject, ObservableObject, CBCentralManagerDelegate, CBPeripheralDelegate {
    struct Device: Identifiable, Codable {
        let id: UUID
        let name: String
    }

    private struct ScanResponse: Codable {
        let requestID: String
        let devices: [Device]
        let error: String?
    }

    private struct ConnectionStatusResponse: Codable {
        let requestID: String
        let connected: Bool
        let receiverName: String?
        let receiverID: String?
        let status: String
    }

    struct Reading: Codable {
        let sender: UInt32
        let point: TrackerPosition
        let received: Date
        var timing: ReportTiming? // Missing on pre-1.2 saved positions.
    }

    private enum GATT {
        static let service = CBUUID(string: "6BA1B218-15A8-461F-9FA8-5DCAE273EAFD")
        static let send = CBUUID(string: "F75C76D2-129E-4DAD-A1DD-7866124401E7")
        static let read = CBUUID(string: "2C55E69E-4993-11ED-B878-0242AC120002")
        static let notify = CBUUID(string: "ED9DA18C-A800-4F66-A670-AA7547E34453")
    }

    // Bind consent and restoration to both the paired peripheral and mesh node.
    // Never infer ownership from an advertised name or a channel slot.
    // A hike may recover only within this process and for this verified radio.
    let history = HikeHistory()
    @Published private(set) var recovery: HikeRecovery?
    private var retryWork: DispatchWorkItem?
    private var cancelling: CBPeripheral?
    private var retainedChats: [String: ChannelChat] = [:]
    private var epoch = UUID()
    @Published private(set) var hikeStart: Date?
    @Published private(set) var hikeNotice: String?
    var hiking: Bool { hikeStart != nil }
    var endBackgroundLocation: (() -> Void)?
    var canStartHike: Bool {
        connected && !hiking && !gpsBusy && !downloadingNodes && pendingMessage == nil && fetchID == nil
    }

    func startHike() {
        guard canStartHike else { return }
        hikeNotice = nil
        HikingAlerts.shared.cancelInterruption()
        history.note(usePhone ? "Hike started • iPhone GPS" : "Hike started • receiver GPS")
        hikeStart = Date()
    }

    func stopHike(_ reason: String? = nil) {
        guard hiking else { return }
        let interrupted = recovery != nil
        recovery = nil
        HikeRecovery.cancelRetry(&retryWork)
        HikingAlerts.shared.cancelInterruption()
        history.note("Hike stopped")
        hikeStart = nil
        hikeNotice = reason
        // A BLE loss can wake us without a SwiftUI render pass.
        endBackgroundLocation?()
        if interrupted { disconnect("", recoverable: false) }
    }

    // Outside a hike, suspend idle FromNum notifications to avoid unnecessary
    // background wakes. On return explicitly drain packets queued by the radio.
    private var signalCharacteristic: CBCharacteristic?
    private var backgrounded = false
    private var notificationChange = false
    func setBackgrounded(_ value: Bool) {
        backgrounded = value
        guard connected, let active, let signalCharacteristic, !notificationChange else { return }
        let listen = !backgrounded || hiking || downloadingNodes || pendingMessage != nil || gpsBusy || fetchID != nil
        guard signalCharacteristic.isNotifying != listen else { return }
        notificationChange = true
        active.setNotifyValue(listen, for: signalCharacteristic)
    }

    func flushChats() {
        for i in chats.indices where chats[i].pendingSave { chats[i].flush() }
        for key in Array(retainedChats.keys) {
            retainedChats[key]?.flush()
            if retainedChats[key]?.pendingSave == false { retainedChats.removeValue(forKey: key) }
        }
    }

    @Published private(set) var usePhone = false
    @Published private(set) var gpsStatus = "Connect to configure GPS."
    @Published private(set) var gpsBusy = false
    private var firmware = ""
    private var gpsSettings: MeshProtocol.GPSSettings?
    private var gpsToken: UUID?
    private var changingMode = false
    // Keep the last acknowledgement even when the rate limiter resets after fix loss.
    @Published private(set) var lastSuccessfulSupply: Date?
    private var lastSupply: Date?
    private var lastPositionWrite: Date?
    private var gpsKey: String? {
        Self.gpsKey(device: active?.identifier, node: localID)
    }

    static func gpsKey(device: UUID?, node: UInt32?) -> String? {
        guard let device, let node, node != 0, node != UInt32.max else { return nil }
        return "gps.\(device.uuidString).\(node)"
    }
    private var preference: String {
        guard let gpsKey else { return "" }
        return UserDefaults.standard.string(forKey: gpsKey) ?? ""
    }
    private var supportedGPS: Bool {
        firmware == "2.7.26.54e0d8d" && gpsSettings?.fixed == false && gpsKey != nil
    }
    var canChangeGPS: Bool {
        connected && supportedGPS && !gpsBusy && pendingMessage == nil && !downloadingNodes
    }
    var needsRestore: Bool { preference == "restore" && gpsSettings?.mode == 0 }

    private func verifySource() {
        lastSupply = nil
        lastSuccessfulSupply = nil
        usePhone = false
        guard supportedGPS, let settings = gpsSettings, let gpsKey else {
            gpsStatus = gpsSettings?.fixed == true ? "Fixed position active. GPS switching unavailable." :
                "GPS switching requires verified position settings and firmware 2.7.26.54e0d8d."
            return
        }
        if settings.mode == 1 {
            gpsStatus = preference.hasPrefix("phone") ?
                "Onboard GPS still enabled. Phone sharing paused. Select iPhone to retry." :
                "Onboard GPS enabled."
            UserDefaults.standard.removeObject(forKey: gpsKey)
        } else if needsRestore {
            gpsStatus = "Onboard GPS still disabled. Retry restoring it."
        } else if preference.hasPrefix("phone") {
            usePhone = true
            gpsStatus = "iPhone sharing on • Waiting for a fresh fix."
        } else {
            gpsStatus = settings.mode == 2 ? "Receiver reports no onboard GPS." : "Onboard GPS was already disabled."
        }
    }

    /// Only restore a receiver that this app disabled, including interrupted restores.
    static func gpsChange(phone: Bool, mode: UInt32, preference: String) -> (restore: Bool, write: Bool) {
        let restore = preference == "phoneRestore" || (preference == "restore" && mode == 0)
        return (restore, phone ? mode == 1 : (restore && mode == 0))
    }

    /// Called only after the user confirms a source change for this session.
    func chooseGPS(phone: Bool, session: UUID) {
        guard !hiking, session == chatSession, canChangeGPS, let gpsKey, let settings = gpsSettings,
              let active, let output, let localID else { return }
        let (restore, writeMode) = Self.gpsChange(phone: phone, mode: settings.mode, preference: preference)
        if writeMode {
            guard let data = settings.change(enabled: !phone, receiver: localID),
                  data.count <= active.maximumWriteValueLength(for: .withResponse) else {
                gpsStatus = "Cannot safely write GPS configuration."
                return
            }
            // Store intent before a possible reboot. Never send phone fixes until
            // a new handshake confirms that the internal GPS is off.
            if !phone { UserDefaults.standard.set(Date(), forKey: gpsKey + ".cutoff") }
            UserDefaults.standard.set(phone ? "phoneRestore" : "restore", forKey: gpsKey)
            usePhone = false
            handheld = nil
            gpsStatus = "Changing GPS mode. Reconnect to verify."
            writeGPS(data, changing: true, peripheral: active, output: output)
        } else {
            if !phone { UserDefaults.standard.set(Date(), forKey: gpsKey + ".cutoff") }
            UserDefaults.standard.set(phone ? (restore ? "phoneRestore" : "phone") : "", forKey: gpsKey)
            handheld = nil
            verifySource()
        }
    }

    /// Foreground timer and hiking callbacks share this freshness and rate gate. LoRa timing belongs to the radio.
    func supplyPhoneFix(_ fix: SharedFix?) {
        guard usePhone, canChangeGPS, gpsSettings?.mode != 1, let active, let output, let localID else { return }
        guard let fix, fix.recent else {
            lastSupply = nil
            gpsStatus = "Sharing paused • Waiting for a fresh iPhone fix."
            return
        }
        // Firmware throttles all client POSITION_APP packets on the same port.
        if let lastPositionWrite, Date().timeIntervalSince(lastPositionWrite) < 11 { return }
        if let lastSupply, Date().timeIntervalSince(lastSupply) < 60 { return }
        guard let data = MeshProtocol.supply(fix, receiver: localID),
              data.count <= active.maximumWriteValueLength(for: .withResponse) else {
            gpsStatus = "Cannot write phone position."
            return
        }
        writeGPS(data, changing: false, peripheral: active, output: output)
    }

    private func writeGPS(_ data: Data, changing: Bool, peripheral: CBPeripheral, output: CBCharacteristic) {
        let token = UUID()
        gpsToken = token
        gpsBusy = true
        changingMode = changing
        peripheral.writeValue(data, for: output, type: .withResponse)
        DispatchQueue.main.asyncAfter(deadline: .now() + 15) { [weak self] in
            guard let self, self.gpsToken == token else { return }
            // A late callback must never complete an unrelated chat write.
            self.history.note("GPS write timed out")
            self.disconnect("GPS write timed out. Retry to verify the receiver.")
        }
    }

    @Published private(set) var fetchStatus: String?
    @Published private(set) var fetchID: UUID?
    private var fetchedTexts = 0

    var canFetchMessages: Bool {
        connected && !gpsBusy && !downloadingNodes && pendingMessage == nil && fetchID == nil
    }

    /// Check the handheld's shared FromRadio queue once. Join an active drain
    /// and request one extra read if its empty response was already in flight.
    func fetchMessages() {
        guard canFetchMessages, active != nil, input != nil else { return }
        let token = UUID()
        fetchID = token
        fetchedTexts = 0
        fetchStatus = "Checking handheld…"
        if readingFrame { notified = true }
        else { readNext() }

        // Expire only this UI request. CoreBluetooth still owns any pending read.
        DispatchQueue.main.asyncAfter(deadline: .now() + 20) { [weak self] in
            guard let self, self.fetchID == token else { return }
            self.fetchID = nil
            self.fetchStatus = "Queue check incomplete. Try again or reconnect."
        }
    }

    private func finishFetch() {
        guard fetchID != nil else { return }
        fetchID = nil
        let result = fetchedTexts == 0 ? "No new messages" :
            (fetchedTexts == 1 ? "1 new message" : "\(fetchedTexts) new messages")
        fetchStatus = "\(result) • Checked \(Date().formatted(date: .omitted, time: .standard))"
    }

    @Published private(set) var chatSession = UUID()
    @Published private(set) var chats: [ChannelChat] = []
    @Published var fastConnection = true
    @Published private(set) var downloadingNodes = false
    @Published private(set) var directoryStatus: String?
    private var syncRequest: MeshProtocol.SyncRequest?

    /// Consume the matching completion once. Late replies cannot complete another request type.
    static func consumeCompletion(_ id: UInt32, pending: inout MeshProtocol.SyncRequest?) -> MeshProtocol.SyncRequest? {
        guard let request = pending, request.rawValue == id else { return nil }
        pending = nil
        return request
    }
    private var directoryStart: TimeInterval = 0
    private var directoryCount = 0

    @Published private(set) var pendingMessage: UUID?
    // The second packet is bound to the confirmed conversation, never a slot alone.
    private var nextPosition: (chat: UUID, data: Data)?
    private var textResult: String?
    private var writeToken: UUID?
    private var hops: UInt32 = 3

    @Published private(set) var eraseFailed = false

    func clearHistory() {
        guard pendingMessage == nil else { return }
        do {
            try ChannelChat.eraseHistory()
            retainedChats.removeAll()
            HikingAlerts.shared.clear()
            for index in chats.indices { chats[index].clear() }
            eraseFailed = false
        } catch {
            eraseFailed = true
        }
    }

    func markRead(_ id: UUID) {
        if let index = chats.firstIndex(where: { $0.id == id }), chats[index].unread > 0 {
            chats[index].markRead()
        }
    }

    /// Return a local validation error without consuming the draft. Only one
    /// GATT write can be outstanding because its callback carries no message ID.
    func sendText(_ text: String, to id: UUID) -> String? {
        submit(text, fix: nil, to: id)
    }

    func share(_ fix: SharedFix, assistance: Bool, to id: UUID) -> String? {
        guard fix.fromPhone == usePhone else { return "Source changed. Reopen the preview." }
        guard fix.recent else { return "Fix expired. Refresh your position." }
        return submit(fix.message(assistance: assistance), fix: fix, to: id)
    }

    static func shouldAlert(added: Bool, connected: Bool, hiking: Bool) -> Bool {
        added && connected && hiking
    }

    /// Reject whitespace, invalid packet parameters and writes larger than the negotiated link.
    static func messageData(_ text: String, slot: UInt32, hops: UInt32, limit: @autoclosure () -> Int) -> Data? {
        guard !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
              let data = MeshProtocol.broadcast(text, channel: slot, hops: hops),
              data.count <= limit() else { return nil }
        return data
    }

    private func submit(_ text: String, fix: SharedFix?, to id: UUID) -> String? {
        guard connected, let active, let output, let localID,
              let index = chats.firstIndex(where: { $0.id == id }) else {
            return "Reconnect and choose the channel again."
        }
        guard !gpsBusy else { return "GPS update in progress. Try again shortly." }
        guard !downloadingNodes else { return "Wait for the node download to finish." }
        guard pendingMessage == nil else { return "Wait for the previous write." }
        guard let data = Self.messageData(text, slot: chats[index].slot, hops: hops,
                                          limit: active.maximumWriteValueLength(for: .withResponse)) else {
            return "Enter a shorter, non-empty message."
        }
        if let fix {
            if let lastPositionWrite, Date().timeIntervalSince(lastPositionWrite) < 11 {
                return "Receiver position rate limit. Retry in a few seconds or send ordinary text now."
            }
            let position = MeshProtocol.position(fix, channel: chats[index].slot, hops: hops)
            guard position.count <= active.maximumWriteValueLength(for: .withResponse) else {
                return "Bluetooth cannot write the position packet."
            }
            nextPosition = (id, position)
        }
        let message = ChannelChat.Message(sender: localID, packet: 0, text: text,
                                          delivery: "Sending to handheld…")
        chats[index].append(message)
        pendingMessage = message.id
        write(data, using: active, output: output)
        return nil
    }

    private func write(_ data: Data, using active: CBPeripheral, output: CBCharacteristic) {
        let token = UUID()
        writeToken = token
        active.writeValue(data, for: output, type: .withResponse)
        DispatchQueue.main.asyncAfter(deadline: .now() + 15) { [weak self] in
            guard let self, self.writeToken == token else { return }
            // Keep the write slot reserved until the callback or disconnect.
            // A late response must never confirm a subsequent message.
            self.interruptWrite("Timed out • reconnect before sending again")
        }
    }

    /// A transport timeout cannot establish delivery over the mesh.
    static func interruptedStatus(_ reason: String, textResult: String?, positionQueued: Bool) -> String {
        if let textResult { return "\(textResult) • Position unconfirmed • \(reason)" }
        if positionQueued { return "Text unconfirmed • Position not sent • \(reason)" }
        return "Transmission unconfirmed • \(reason)"
    }

    private func interruptWrite(_ reason: String) {
        updateDelivery(Self.interruptedStatus(reason, textResult: textResult, positionQueued: nextPosition != nil))
        nextPosition = nil
        textResult = nil
        writeToken = nil
    }

    private func updateDelivery(_ status: String) {
        guard let pendingMessage else { return }
        for index in chats.indices {
            chats[index].finish(pendingMessage, status: status)
        }
    }

    @Published private(set) var status = "Disconnected"
    @Published private(set) var devices: [Device] = []
    @Published private(set) var scanning = false
    @Published private(set) var receiverName: String?
    @Published private(set) var connected = false
    @Published private(set) var senders: [UInt32] = []
    @Published private(set) var tracker: UInt32?
    private var requestedReceiver: String?
    private var scanResultRequestID: String?
    // The profile store filters this live stream by saved ID. Detail state stays selected-only.
    let batteries = PassthroughSubject<(sender: UInt32, level: UInt32, received: Date, timing: ReportTiming), Never>()
    @Published private(set) var sessionStart: Date?
    // Check saved reports too, including after a reconnect or profile switch.
    var savedTiming: ((UInt32) -> ReportTiming?)?
    let positions = PassthroughSubject<Reading, Never>()
    @Published private(set) var reading: Reading?
    @Published private(set) var noFix = false
    @Published private(set) var handheldBattery: (level: UInt32, received: Date?, timing: ReportTiming?)?
    @Published private(set) var handheld: (point: TrackerPosition, timestamp: Date?)?
    @Published private(set) var localID: UInt32?

    @Published private(set) var savedReceiver: Device?
    @Published private(set) var bluetoothReady = false
    @Published private(set) var storageWarning: String?
    var receiverIdentifier: String? { active.map { String($0.identifier.uuidString.prefix(8)) } }
    private var launchAttemptPending = true

    // The app supplies local profile labels without sending them over BLE.
    var alertSenderLabel: ((UInt32, String?) -> String?)?
    private var shortNames: [UInt32: String] = [:]

    /// Short names can collide or change. Only the numeric ID selects a tracker.
    func shortName(for id: UInt32) -> String? { shortNames[id] }

    private var central: CBCentralManager!
    private var found: [UUID: CBPeripheral] = [:]
    private var active: CBPeripheral?
    private var input: CBCharacteristic?
    private var output: CBCharacteristic?
    private var requested = false
    private var acknowledged = false
    private var synced = false
    private var readingFrame = false
    private var notified = false
    private var timeout: DispatchWorkItem?

    override init() {
        super.init()
        do {
            let data = try Data(contentsOf: receiverFile())
            savedReceiver = try JSONDecoder().decode(Device.self, from: data)
        } catch CocoaError.fileReadNoSuchFile {
            // First launch has no preferred handheld.
        } catch {
            storageWarning = "Could not load the last receiver. Scan to select one."
        }
        central = CBCentralManager(delegate: self, queue: .main)
    }

    // The CoreBluetooth identifier belongs to this phone. Keep it out of backups.
    private func receiverFile() throws -> URL {
        let directory = try FileManager.default.url(for: .applicationSupportDirectory,
            in: .userDomainMask, appropriateFor: nil, create: true)
        return directory.appendingPathComponent("last-receiver.json")
    }

    private func remember(_ peripheral: CBPeripheral) {
        let device = Device(id: peripheral.identifier, name: receiverName ?? "Meshtastic")
        savedReceiver = device
        do {
            var url = try receiverFile()
            try JSONEncoder().encode(device).write(to: url, options: [.atomic, .completeFileProtection])
            var attributes = URLResourceValues()
            attributes.isExcludedFromBackup = true
            try url.setResourceValues(attributes)
            storageWarning = nil
        } catch {
            storageWarning = "Could not persist the receiver preference. \(error.localizedDescription)"
        }
    }

    /// Clear only this app's receiver preference and current discovery session.
    /// Keep the connection intact if the preference cannot be removed.
    func resetReceivers() {
        do {
            try FileManager.default.removeItem(at: receiverFile())
        } catch CocoaError.fileNoSuchFile {
            // A first scan can be reset before any receiver has been saved.
        } catch {
            storageWarning = "Could not reset the receiver. \(error.localizedDescription)"
            return
        }
        launchAttemptPending = false
        storageWarning = nil
        savedReceiver = nil
        usePhone = false
        for key in UserDefaults.standard.dictionaryRepresentation().keys where key.hasPrefix("gps.") && !key.hasSuffix(".cutoff") {
            let saved = UserDefaults.standard.string(forKey: key)
            UserDefaults.standard.set(saved == "phoneRestore" || saved == "restore" ? "restore" : "", forKey: key)
        }
        chatSession = UUID()
        chats.removeAll()
        disconnect("Receiver reset. Scan for receivers.", recoverable: false)
    }

    /// Attempt only the saved Bluetooth ID. Names can be shared by nearby radios.
    func retryReceiver() {
        guard recovery == nil, central.state == .poweredOn, active == nil, !scanning, let savedReceiver else { return }
        guard let peripheral = central.retrievePeripherals(withIdentifiers: [savedReceiver.id]).first else {
            status = "Disconnected • Saved receiver unknown to iOS. Scan for receivers."
            return
        }
        beginConnection(peripheral, name: savedReceiver.name, reconnecting: true)
    }

    func centralManagerDidUpdateState(_ central: CBCentralManager) {
        bluetoothReady = central.state == .poweredOn
        if bluetoothReady {
            if recovery != nil { resumeLink(); return }
            guard active == nil, !scanning else { return }
            if requestedReceiver != nil || scanResultRequestID != nil {
                beginScan()
                return
            }
            status = "Disconnected"
            // Consume this once, even if the user later cancels or toggles Bluetooth.
            if launchAttemptPending {
                launchAttemptPending = false
                retryReceiver()
            }
            return
        }
        let reason: String
        switch central.state {
        case .unauthorized: reason = "Allow Bluetooth in Settings → Privacy & Security."
        case .unsupported: reason = "Bluetooth LE unavailable."
        case .poweredOff: reason = "Turn on Bluetooth."
        default: reason = "Waiting for Bluetooth."
        }
        if hiking { history.note("Bluetooth state " + String(central.state.rawValue)) }
        let unavailable = central.state == .unauthorized || central.state == .unsupported
        let interrupted = unavailable && hiking
        disconnect(reason, recoverable: !unavailable)
        if interrupted { HikingAlerts.shared.interruption(after: 1) }
    }

    func scan() {
        requestedReceiver = nil
        beginScan()
    }

    func scanForSelection(requestID: String) {
        scanResultRequestID = requestID
        requestedReceiver = nil
        guard !requestID.isEmpty else {
            status = "Invalid receiver scan request."
            publishScanResults(error: status)
            return
        }
        guard recovery == nil, !hiking else {
            status = "Cannot scan for a receiver while reconnecting or Hiking Mode is active."
            publishScanResults(error: status)
            return
        }
        guard active == nil else {
            status = "Disconnect the current receiver before scanning for another."
            publishScanResults(error: status)
            return
        }

        launchAttemptPending = false
        if bluetoothReady {
            beginScan()
        } else {
            status = "Waiting for Bluetooth to scan for receivers…"
        }
    }

    func connectToReceiver(matching selector: String) {
        let selector = selector.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !selector.isEmpty else {
            status = "A receiver name or Bluetooth UUID is required."
            return
        }
        guard recovery == nil, !hiking else {
            status = "Cannot scan for a receiver while reconnecting or Hiking Mode is active."
            return
        }
        if let active {
            let matchesActive = active.identifier.uuidString.caseInsensitiveCompare(selector) == .orderedSame ||
                receiverName?.localizedCaseInsensitiveCompare(selector) == .orderedSame
            status = matchesActive
                ? "Connected to \(receiverName ?? "receiver")."
                : "Disconnect the current receiver before connecting to a different one."
            return
        }

        launchAttemptPending = false
        requestedReceiver = selector
        if bluetoothReady {
            beginScan()
        } else {
            status = "Waiting for Bluetooth to scan for \(selector)…"
        }
    }

    private func beginScan() {
        guard recovery == nil else { return }
        guard central.state == .poweredOn, active == nil else { return }
        found.removeAll()
        devices.removeAll()
        scanning = true
        status = "Searching for receivers…"
        central.scanForPeripherals(withServices: [GATT.service])
        armTimeout(15) { [weak self] in self?.stopScan() }
    }

    func stopScan() {
        guard scanning else { return }
        central.stopScan()
        scanning = false
        timeout?.cancel()
        if let selector = requestedReceiver {
            requestedReceiver = nil
            let matches = devices.filter {
                $0.id.uuidString.caseInsensitiveCompare(selector) == .orderedSame ||
                    $0.name.localizedCaseInsensitiveCompare(selector) == .orderedSame
            }
            guard matches.count == 1, let device = matches.first else {
                status = matches.isEmpty
                    ? "Disconnected • No receiver matched \(selector)"
                    : "Disconnected • Multiple receivers matched \(selector); use a Bluetooth UUID."
                return
            }
            connect(device)
            return
        }
        publishScanResults()
        status = devices.isEmpty ? "Disconnected • No receivers found" : "Disconnected • Select a receiver"
    }

    private func publishScanResults(error: String? = nil) {
        guard let requestID = scanResultRequestID else { return }
        scanResultRequestID = nil
        do {
            let directory = try FileManager.default.url(for: .applicationSupportDirectory,
                in: .userDomainMask, appropriateFor: nil, create: true)
            let url = directory.appendingPathComponent("receiver-scan-results.json")
            let response = ScanResponse(requestID: requestID, devices: devices, error: error)
            try JSONEncoder().encode(response).write(to: url, options: .atomic)
        } catch {
            status = "Could not save receiver scan results: \(error.localizedDescription)"
        }
    }

    func exportConnectionStatus(requestID: String) {
        guard !requestID.isEmpty else { return }
        do {
            let directory = try FileManager.default.url(for: .applicationSupportDirectory,
                in: .userDomainMask, appropriateFor: nil, create: true)
            let url = directory.appendingPathComponent("receiver-connection-status.json")
            let response = ConnectionStatusResponse(
                requestID: requestID,
                connected: connected,
                receiverName: connected ? receiverName : nil,
                receiverID: connected ? active?.identifier.uuidString : nil,
                status: status
            )
            try JSONEncoder().encode(response).write(to: url, options: .atomic)
        } catch {
            storageWarning = "Could not export connection status: \(error.localizedDescription)"
        }
    }

    func centralManager(_ central: CBCentralManager, didDiscover peripheral: CBPeripheral,
                        advertisementData: [String: Any], rssi RSSI: NSNumber) {
        guard scanning, found[peripheral.identifier] == nil else { return }
        found[peripheral.identifier] = peripheral
        let name = advertisementData[CBAdvertisementDataLocalNameKey] as? String
        devices.append(Device(id: peripheral.identifier, name: name ?? peripheral.name ?? "Meshtastic"))
        if requestedReceiver?.caseInsensitiveCompare(peripheral.identifier.uuidString) == .orderedSame {
            stopScan()
        }
    }

    func connect(_ device: Device) {
        guard recovery == nil else { return }
        guard active == nil, let peripheral = found[device.id] else { return }
        beginConnection(peripheral, name: device.name, reconnecting: false)
    }

    private func beginConnection(_ peripheral: CBPeripheral, name: String, reconnecting: Bool) {
        stopScan()
        if recovery == nil { usePhone = false }
        chatSession = UUID()
        chats.removeAll()
        hops = 3
        active = peripheral
        receiverName = name
        devices.removeAll()
        found.removeAll()
        reading = nil
        noFix = false
        status = reconnecting ? "Reconnecting…" : "Connecting…"
        peripheral.delegate = self
        central.connect(peripheral)
        // Let Core Bluetooth wait for range even when iOS suspends the app.
        // Discovery and sync still have deadlines once the link is established.
        if recovery != nil { return }
        // Limit the wait for an out-of-range saved radio. Pairing gets its own deadline.
        armTimeout(reconnecting ? 15 : 45) { [weak self] in
            self?.disconnect("Connection timed out. Retry or scan for receivers.")
        }
    }

    /// Keep a historical fix visible on link loss. A new session clears it.
    func disconnect(_ reason: String = "", recoverable: Bool = true) {
        launchAttemptPending = false
        requestedReceiver = nil
        if scanResultRequestID != nil {
            publishScanResults(error: "Receiver scan cancelled by disconnect.")
        }
        let resume = hiking && recoverable && !reason.isEmpty
        if resume, recovery == nil, let active, let localID, connected {
            recovery = HikeRecovery(device: active.identifier, node: localID, phone: usePhone,
                                    mode: gpsSettings?.mode, fixed: gpsSettings?.fixed, firmware: firmware)
            history.note("Link interrupted • recovery started")
            HikingAlerts.shared.interruption(after: 60)
        }
        let retry = HikeRecovery.canRetry(hiking: hiking, recoverable: recoverable,
                                          reason: reason, pending: recovery)
        if !retry {
            let failed = hiking && recoverable && !reason.isEmpty
            recovery = nil
            stopHike(reason.isEmpty ? nil : "Hiking ended • Check the link and start again.")
            if failed { HikingAlerts.shared.interruption(after: 1) }
        }
        HikeRecovery.cancelRetry(&retryWork)
        epoch = UUID()
        flushChats()
        signalCharacteristic = nil
        notificationChange = false
        stopScan()
        timeout?.cancel()
        if let peripheral = active {
            active = nil
            peripheral.delegate = nil
            if retry && central.state == .poweredOn && peripheral.state != .disconnected {
                cancelling = peripheral
                // Never overlap two sessions if iOS fails to acknowledge teardown.
                let token = epoch
                DispatchQueue.main.asyncAfter(deadline: .now() + 10) { [weak self] in
                    guard let self, self.epoch == token, self.cancelling != nil else { return }
                    self.history.note("Bluetooth cancellation timed out")
                    self.disconnect("Bluetooth cancellation timed out. Check the handheld.", recoverable: false)
                    HikingAlerts.shared.interruption(after: 1)
                }
            }
            if central.state == .poweredOn && peripheral.state != .disconnected {
                central.cancelPeripheralConnection(peripheral)
            }
        }
        if !retry || central.state != .poweredOn { cancelling = nil }
        input = nil
        output = nil
        if writeToken != nil { interruptWrite("Disconnected") }
        pendingMessage = nil
        // Protected history files cannot be reopened while locked. Carry the
        // transcript across attempts, but only into the identical channel.
        if retry {
            for chat in chats { retainedChats[chat.historyKey] = chat }
        } else {
            retainedChats = retainedChats.filter { $0.value.pendingSave }
        }
        firmware = ""
        lastPositionWrite = nil
        lastSuccessfulSupply = nil
        gpsSettings = nil
        gpsToken = nil
        gpsBusy = false
        gpsStatus = changingMode ? "Reconnect after reboot to verify GPS mode." : "Disconnected • GPS feed stopped."
        changingMode = false
        fetchID = nil
        fetchStatus = nil
        connected = false
        downloadingNodes = false
        directoryStatus = nil
        syncRequest = nil
        sessionStart = nil
        acknowledged = false
        synced = false
        requested = false
        readingFrame = false
        notified = false
        receiverName = nil
        localID = nil
        handheld = nil
        handheldBattery = nil
        senders.removeAll()
        shortNames.removeAll()
        devices.removeAll()
        found.removeAll()
        status = reason.isEmpty ? "Disconnected" : "Disconnected • \(reason)"
        if retry {
            history.note("Recovery waiting • " + failureCategory(reason))
            resumeLink()
        }
    }

    private func failureCategory(_ reason: String) -> String {
        if reason.contains("timed out") { return "timeout" }
        if reason.contains("restarted") { return "radio restart" }
        if reason.contains("position write") { return "phone position write" }
        return "Bluetooth or setup interrupted"
    }

    /// Keep a single pending request. Never scan for a different radio or
    /// start another write before cancellation of the previous link completes.
    private func resumeLink() {
        guard let recovery,
              let delay = recovery.retryDelay(hiking: hiking, hasActiveLink: active != nil,
                                             retryQueued: retryWork != nil, cancelling: cancelling != nil,
                                             poweredOn: central.state == .poweredOn) else { return }
        let token = epoch
        let work = DispatchWorkItem { [weak self] in
            guard let self else { return }
            let action = HikeRecovery.retryAction(scheduledEpoch: token, currentEpoch: self.epoch,
                                                  pending: self.recovery, poweredOn: self.central.state == .poweredOn,
                                                  hasActiveLink: self.active != nil)
            guard action != .ignore else { return }
            self.retryWork = nil
            guard action == .reconnect else { return }
            guard let device = self.central.retrievePeripherals(withIdentifiers: [recovery.device]).first else {
                self.rejectRecovery()
                return
            }
            self.recovery?.attempts += 1
            self.history.note("Reconnect attempt " + String(recovery.attempts + 1))
            self.beginConnection(device, name: self.savedReceiver?.name ?? "Handheld", reconnecting: true)
        }
        retryWork = work
        if delay == 0 { work.perform() }
        else { DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: work) }
    }

    private func rejectRecovery() {
        history.note("Reconnect rejected • identity or GPS verification")
        disconnect("Cannot verify the original handheld and GPS settings. Check Tracking.", recoverable: false)
        HikingAlerts.shared.interruption(after: 1)
    }

    private func finishedCancellation(_ peripheral: CBPeripheral) -> Bool {
        guard peripheral === cancelling else { return false }
        cancelling = nil
        resumeLink()
        return true
    }

    func clearSelection() {
        tracker = nil
        reading = nil
        noFix = false
    }

    /// Changing sender invalidates both the previous coordinates and their age.
    func select(_ id: UInt32) {
        guard id != 0, id != UInt32.max, id != localID, tracker != id else { return }
        tracker = id
        reading = nil
        noFix = false
    }

    private func armTimeout(_ seconds: Double, action: @escaping () -> Void) {
        timeout?.cancel()
        let work = DispatchWorkItem(block: action)
        timeout = work
        DispatchQueue.main.asyncAfter(deadline: .now() + seconds, execute: work)
    }

    func centralManager(_ central: CBCentralManager, didConnect peripheral: CBPeripheral) {
        guard peripheral === active else { return }
        armTimeout(45) { [weak self] in self?.disconnect("Receiver setup timed out.") }
        status = "Discovering radio service…"
        peripheral.discoverServices([GATT.service])
    }

    func centralManager(_ central: CBCentralManager, didFailToConnect peripheral: CBPeripheral,
                        error: Error?) {
        if finishedCancellation(peripheral) { return }
        guard peripheral === active else { return }
        if hiking { history.note("Connection failed. BLE code " + String((error as NSError?)?.code ?? 0)) }
        disconnect(error?.localizedDescription ?? "Connection failed.")
    }

    func centralManager(_ central: CBCentralManager, didDisconnectPeripheral peripheral: CBPeripheral,
                        error: Error?) {
        if finishedCancellation(peripheral) { return }
        guard peripheral === active else { return }
        if hiking { history.note("Receiver link lost. BLE code " + String((error as NSError?)?.code ?? 0)) }
        disconnect(error?.localizedDescription ?? "Receiver link lost.")
    }

    func peripheral(_ peripheral: CBPeripheral, didDiscoverServices error: Error?) {
        guard peripheral === active else { return }
        guard error == nil, let service = peripheral.services?.first(where: { $0.uuid == GATT.service })
        else { return disconnect(error?.localizedDescription ?? "Missing Meshtastic service.") }
        peripheral.discoverCharacteristics([GATT.read, GATT.send, GATT.notify], for: service)
    }

    func peripheral(_ peripheral: CBPeripheral, didDiscoverCharacteristicsFor service: CBService,
                    error: Error?) {
        guard peripheral === active else { return }
        let attributes = service.characteristics ?? []
        input = attributes.first { $0.uuid == GATT.read }
        output = attributes.first { $0.uuid == GATT.send }
        guard error == nil, input?.properties.contains(.read) == true,
              output?.properties.contains(.write) == true,
              let signal = attributes.first(where: { $0.uuid == GATT.notify }),
              signal.properties.contains(.notify) else {
            return disconnect(error?.localizedDescription ?? "Missing Meshtastic characteristics.")
        }
        status = "Pair if prompted…"
        signalCharacteristic = signal
        peripheral.setNotifyValue(true, for: signal)
    }

    func peripheral(_ peripheral: CBPeripheral, didUpdateNotificationStateFor characteristic: CBCharacteristic,
                    error: Error?) {
        guard peripheral === active, characteristic === signalCharacteristic else { return }
        if notificationChange {
            notificationChange = false
            if let error { return disconnect(error.localizedDescription) }
            setBackgrounded(backgrounded)
            if characteristic.isNotifying && !notificationChange { readNext() }
            return
        }
        guard error == nil, characteristic.isNotifying, let output else {
            return disconnect(error?.localizedDescription ?? "Receiver notifications unavailable.")
        }
        guard !requested else { return }
        requested = true
        let request: MeshProtocol.SyncRequest = fastConnection ? .fast : .full
        syncRequest = request
        status = fastConnection ? "Synchronising receiver…" : "Synchronising receiver and node names…"
        peripheral.writeValue(request.data, for: output, type: .withResponse)
        armTimeout(180) { [weak self] in self?.disconnect("Radio sync timed out.") }
    }

    /// Refresh the directory in this BLE session. The write callback is shared
    /// with chat, so never overlap this request with an outbound message pair.
    func downloadNodes() {
        guard connected, !hiking, !gpsBusy, !downloadingNodes, pendingMessage == nil,
              let active, let output else { return }
        fetchID = nil
        fetchStatus = nil
        directoryCount = 0
        directoryStart = ProcessInfo.processInfo.systemUptime
        directoryStatus = "Downloading node database…"
        downloadingNodes = true
        syncRequest = .nodes
        acknowledged = false
        active.writeValue(MeshProtocol.SyncRequest.nodes.data, for: output, type: .withResponse)
        watchDirectory()
    }

    private func watchDirectory() {
        let remaining = 180 - (ProcessInfo.processInfo.systemUptime - directoryStart)
        armTimeout(max(0, min(30, remaining))) { [weak self] in
            guard let self, self.downloadingNodes else { return }
            // A stalled handheld may still be in configuration mode.
            self.disconnect("Node download timed out. Reconnect with Fast connection.")
        }
    }

    private func finishDirectoryIfReady() {
        // A read already in flight can return the completion before the write response.
        guard downloadingNodes, acknowledged, syncRequest == nil else { return }
        timeout?.cancel()
        directoryStatus = "Download complete • \(directoryCount) node records"
        downloadingNodes = false
    }

    func peripheral(_ peripheral: CBPeripheral, didWriteValueFor characteristic: CBCharacteristic,
                    error: Error?) {
        guard peripheral === active, characteristic === output else { return }
        defer { if backgrounded { setBackgrounded(true) } }
        if gpsBusy {
            gpsToken = nil
            gpsBusy = false
            if changingMode {
                disconnect(error == nil ? "GPS change requested. Wait for reboot and tap Retry." :
                    "GPS change unconfirmed. Retry to check mode.")
            } else if error != nil {
                history.note("Phone GPS write failed • BLE code " + String((error as NSError?)?.code ?? 0))
                disconnect("Phone position write failed. Retry.")
            } else {
                lastSupply = Date()
                lastSuccessfulSupply = lastSupply
                lastPositionWrite = lastSupply
                gpsStatus = "Phone fix written over Bluetooth • " + Date().formatted(date: .omitted, time: .standard)
            }
            return
        }
        if pendingMessage != nil {
            defer { if writeToken == nil { pendingMessage = nil } }
            // Ignore late completion after timeout. Never send delayed coordinates.
            guard writeToken != nil else { return }
            writeToken = nil
            let result = error == nil ? "sent to handheld" : "Bluetooth write failed"
            if let next = nextPosition {
                nextPosition = nil
                guard connected, let output, chats.contains(where: { $0.id == next.chat }) else {
                    updateDelivery("Text \(result) • Position not sent")
                    return
                }
                // Attempt the native report even if the text write failed.
                textResult = "Text \(result)"
                updateDelivery("Text \(result) • Sending position…")
                lastPositionWrite = Date()
                write(next.data, using: peripheral, output: output)
            } else if let textResult {
                updateDelivery("\(textResult) • Position \(result)")
                self.textResult = nil
            } else {
                updateDelivery(error == nil ? "Sent to handheld" : "Bluetooth write failed")
            }
            return
        }
        if let error { return disconnect(error.localizedDescription) }
        acknowledged = true
        finishDirectoryIfReady()
        readNext()
    }

    // FromNum is a wake-up, not a packet count. Keep exactly one read in flight.
    private func readNext() {
        guard !readingFrame, let active, let input else { return }
        readingFrame = true
        notified = false
        active.readValue(for: input)
    }

    func peripheral(_ peripheral: CBPeripheral, didUpdateValueFor characteristic: CBCharacteristic,
                    error: Error?) {
        guard peripheral === active, characteristic === input || characteristic === signalCharacteristic else { return }
        if let error { return disconnect(error.localizedDescription) }
        if characteristic === signalCharacteristic {
            guard acknowledged else { return }
            notified = true
            readNext()
            return
        }
        readingFrame = false
        guard let data = characteristic.value, !data.isEmpty else {
            // A notification racing this empty read must trigger another drain.
            // Firmware can replay stored positions after config_complete_id.
            // Wait for the first empty read before allowing positions into the UI.
            if notified { readNext() }
            else if connected && !downloadingNodes { finishFetch(); setBackgrounded(backgrounded) }
            else if synced && localID != nil && !connected {
                timeout?.cancel()
                // iOS may retain an old Bluetooth name after the handheld is renamed.
                if let id = localID, let name = shortNames[id] { receiverName = name }
                // A BLE link alone does not establish a usable Meshtastic session.
                if let original = recovery {
                    guard original.accepts(device: peripheral.identifier, node: localID, firmware: firmware,
                                           settings: gpsSettings, supportedGPS: supportedGPS,
                                           preference: preference) else { return rejectRecovery() }
                    verifySource()
                    guard usePhone == original.phone else { return rejectRecovery() }
                    recovery = nil
                    retainedChats = retainedChats.filter { $0.value.pendingSave }
                    HikingAlerts.shared.cancelInterruption()
                    history.note("Hike resumed • radio and GPS verified")
                } else {
                    remember(peripheral)
                    verifySource()
                }
                sessionStart = Date()
                connected = true
                status = "Connected"
                setBackgrounded(backgrounded)
            } else if !connected || downloadingNodes {
                // Some firmware returns an empty read while preparing configuration.
                // A missed notification must not strand the initial handshake.
                let token = epoch
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { [weak self] in
                    guard let self, self.epoch == token, self.active === peripheral, self.acknowledged,
                          (!self.connected || self.downloadingNodes) else { return }
                    self.readNext()
                }
            }
            return
        }
        if let event = MeshProtocol.decode(data, localID: localID, directoryOnly: downloadingNodes) {
            switch event {
            case .firmware(let version):
                if !connected { firmware = version }
            case .gpsSettings(let settings):
                if !connected { gpsSettings = settings }
            case .channel(let slot, let name, let fingerprint):
                chats.removeAll { $0.slot == slot }
                if let name, let localID {
                    let chat = ChannelChat.resume(slot: slot, name: name, receiver: localID,
                                                  fingerprint: fingerprint, retained: &retainedChats)
                    chats.append(chat)
                    chats.sort { $0.slot < $1.slot }
                }
            case .hopLimit(let value):
                hops = value
            case .text(let slot, let sender, let packet, let body, let received):
                // The initial drain can include queued broadcasts. Only chat accepts
                // this backlog. Positions still wait for the first empty read.
                if let localID, sender != localID,
                   let index = chats.firstIndex(where: { $0.slot == slot }) {
                    let added = chats[index].receive(body, sender: sender, packet: packet,
                                                     received: received, duringSetup: !connected)
                    if added && fetchID != nil { fetchedTexts += 1 }
                    // Only alert after the transcript accepts a new remote broadcast.
                    if Self.shouldAlert(added: added, connected: connected, hiking: hiking) {
                        HikingAlerts.shared.received(chat: chats[index],
                            sender: alertSenderLabel?(sender, shortName(for: sender))
                                ?? shortName(for: sender) ?? TrackerProfile.label(sender), text: body,
                            fetching: fetchID != nil, backgrounded: backgrounded)
                    }
                }
            case .identity(let id):
                if let recovery, id != recovery.node { return rejectRecovery() }
                if downloadingNodes { return disconnect("Receiver restarted setup. Reconnect and try full setup.") }
                guard !connected, localID == nil || localID == id else { return disconnect("Receiver identity changed. Reconnect.") }
                localID = id
                if tracker == id { tracker = nil }
            case .shortName(let id, let name):
                // Avoid refreshing the view for every entry in a large directory.
                if shortNames[id] != name {
                    if senders.contains(id) || tracker == id { objectWillChange.send() }
                    shortNames[id] = name
                }
            case .handheldInfo(let name, let level):
                if let name { receiverName = name }
                if let level, handheldBattery?.received == nil { handheldBattery = (level, nil, nil) }
            case .handheld(let point, let timestamp, let external, let cachedBattery, let name):
                if let name { receiverName = name }
                if let cachedBattery, handheldBattery?.received == nil {
                    handheldBattery = (cachedBattery, nil, nil)
                }
                // Do not show a cached external phone fix as a new onboard fix.
                if !external && !usePhone {
                    // A reboot may replay a stored position without its source flag.
                    if let key = gpsKey, let cutoff = UserDefaults.standard.object(forKey: key + ".cutoff") as? Date {
                        guard point != nil, let timestamp, timestamp > cutoff, timestamp <= Date().addingTimeInterval(30) else { break }
                        UserDefaults.standard.removeObject(forKey: key + ".cutoff")
                    }
                    if let timestamp, let previous = handheld?.timestamp, timestamp < previous { break }
                    handheld = point.map { (point: $0, timestamp: timestamp) }
                }
            case .directoryNode(let id, let name):
                if downloadingNodes, syncRequest == .nodes {
                    if let name {
                        shortNames[id] = name
                        if id == localID { receiverName = name }
                    }
                    directoryCount += 1
                    directoryStatus = "Downloading • \(directoryCount) node records"
                    watchDirectory()
                }
            case .complete(let id):
                if let request = Self.consumeCompletion(id, pending: &syncRequest) {
                    if request == .nodes {
                        finishDirectoryIfReady()
                    } else {
                        synced = true
                    }
                }
            case .reboot:
                if connected { return disconnect("Receiver restarted. Scan again.") }
            case .battery(let sender, let level, let timing):
                // Never route the handheld through the saved-dog stream. Startup
                // telemetry may be replayed, so it cannot establish a receipt age.
                if sender == localID {
                    if !timing.precedes(handheldBattery?.timing) {
                        handheldBattery = (level, connected ? Date() : nil, timing)
                    }
                } else if connected {
                    batteries.send((sender, level, Date(), timing))
                }
            case .position(let sender, let point, let timing):
                // Exclude startup backlog and the receiver itself.
                if connected && sender != localID {
                    if !senders.contains(sender) { senders.append(sender) }
                    // Reject regressions before updating either the selected marker or the archive.
                    let current = reading?.sender == sender ? reading?.timing : nil
                    let saved = savedTiming?(sender)
                    if point != nil {
                        guard timing.advancesPosition(over: current),
                              timing.advancesPosition(over: saved) else { break }
                    } else if timing.precedes(current) || timing.precedes(saved) { break }
                    if sender == tracker { noFix = point == nil }
                    if let point {
                        let report = Reading(sender: sender, point: point, received: Date(), timing: timing)
                        if sender == tracker { reading = report }
                        positions.send(report)
                    }
                }
            }
        }
        readNext()
    }
}
