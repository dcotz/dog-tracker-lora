import SwiftUI
import UserNotifications

@main
struct DogTrackingApp: App {
    init() {
        // Register before launch completes, including launches from an alert.
        UNUserNotificationCenter.current().delegate = HikingAlerts.shared
    }

    var body: some Scene {
        WindowGroup {
            TrackingView()
        }
    }
}

/// Local alerts only. Preferences and routing state are updated on the main queue.
final class HikingAlerts: NSObject, ObservableObject, UNUserNotificationCenterDelegate {
    static let shared = HikingAlerts()
    private let center = UNUserNotificationCenter.current()
    @Published private(set) var enabled = UserDefaults.standard.bool(forKey: "hikingMessageAlerts")
    @Published private(set) var blocked = false
    @Published private(set) var requesting = false
    @Published private(set) var issue: String?
    @Published var destination: String?

    @Published private(set) var lastDecision: String?
    private var latestRequest: String?

    func refresh() {
        center.getNotificationSettings { settings in
            DispatchQueue.main.async {
                self.blocked = settings.authorizationStatus == .denied
            }
        }
    }

    func setEnabled(_ value: Bool) {
        issue = nil
        guard value else { save(false); return }
        requesting = true
        center.requestAuthorization(options: [.alert, .sound]) { allowed, error in
            DispatchQueue.main.async {
                self.requesting = false
                self.save(allowed)
                if error != nil { self.issue = "Could not request notifications. Try again." }
                self.refresh()
            }
        }
    }

    private func save(_ value: Bool) {
        if !value { cancelInterruption() }
        enabled = value
        UserDefaults.standard.set(value, forKey: "hikingMessageAlerts")
    }

    /// Called on the BLE main queue. Use the app state at receipt, since a
    /// SwiftUI scene update may still be pending during a background wake.
    /// Evaluate eligibility without constructing a notification or querying permissions.
    static func skipReason(enabled: Bool, blocked: Bool, fetching: Bool, state: UIApplication.State,
                           backgrounded: Bool, unlocked: @autoclosure () -> Bool) -> String? {
        guard enabled else { return "Alerts off" }
        guard !blocked else { return "Permission denied" }
        guard !fetching else { return "Manual fetch" }
        guard state == .background || (state == .inactive && (backgrounded || !unlocked())) else {
            return "Skipped outside background"
        }
        return nil
    }

    func received(chat: ChannelChat, sender: String, text: String,
                  fetching: Bool, backgrounded: Bool) {
        let time = Date().formatted(date: .omitted, time: .standard)
        let state = UIApplication.shared.applicationState
        let phase: String
        switch state {
        case .active: phase = "foreground"
        case .background: phase = "background"
        default: phase = "inactive"
        }
        let prefix = "\(time) • \(phase) • "
        latestRequest = nil
        if let reason = Self.skipReason(enabled: enabled, blocked: blocked, fetching: fetching,
                                        state: state, backgrounded: backgrounded,
                                        unlocked: UIApplication.shared.isProtectedDataAvailable) {
            lastDecision = prefix + reason
            return
        }
        let content = UNMutableNotificationContent()
        content.title = "\(sender) · \(chat.title)"
        content.body = String(text.prefix(180))
        content.sound = .default
        content.threadIdentifier = chat.historyKey
        let request = UNNotificationRequest(identifier: UUID().uuidString, content: content, trigger: nil)
        latestRequest = request.identifier
        lastDecision = prefix + "Submitting to iOS"
        center.add(request) { error in
            DispatchQueue.main.async {
                // A late completion must not replace a newer text's decision.
                guard self.latestRequest == request.identifier else { return }
                if let error {
                    let failure = error as NSError
                    self.lastDecision = prefix + "Failed (\(failure.domain) \(failure.code))"
                } else {
                    self.lastDecision = prefix + "Accepted by iOS"
                }
            }
        }
    }

    private let outageID = "hike.link.interrupted"
    @Published var openTracking = false

    // Schedule once at link loss so delivery does not require a running timer.
    func interruption(after delay: TimeInterval) {
        guard enabled, !blocked else { return }
        let content = UNMutableNotificationContent()
        content.title = "Check your hiking connection"
        content.body = "The handheld link was interrupted. Open Tracking to check GPS sharing and reception."
        content.sound = .default
        let trigger = UNTimeIntervalNotificationTrigger(timeInterval: delay, repeats: false)
        center.add(UNNotificationRequest(identifier: outageID, content: content, trigger: trigger)) { error in
            if error != nil {
                DispatchQueue.main.async { self.issue = "Could not schedule the connection warning." }
            }
        }
    }

    func cancelInterruption() {
        center.removePendingNotificationRequests(withIdentifiers: [outageID])
        center.removeDeliveredNotifications(withIdentifiers: [outageID])
    }

    func clear() {
        let keep = outageID
        center.getPendingNotificationRequests { items in
            self.center.removePendingNotificationRequests(withIdentifiers: items.map { $0.identifier }.filter { $0 != keep })
        }
        center.getDeliveredNotifications { items in
            self.center.removeDeliveredNotifications(withIdentifiers: items.map { $0.request.identifier }.filter { $0 != keep })
        }
        latestRequest = nil
        lastDecision = nil
        destination = nil
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter,
                                didReceive response: UNNotificationResponse,
                                withCompletionHandler completionHandler: @escaping () -> Void) {
        let key = response.notification.request.content.threadIdentifier
        DispatchQueue.main.async {
            if response.actionIdentifier == UNNotificationDefaultActionIdentifier {
                if response.notification.request.identifier == self.outageID {
                    self.destination = nil
                    self.openTracking = true
                } else {
                    self.destination = key
                }
            }
            completionHandler()
        }
    }
}
