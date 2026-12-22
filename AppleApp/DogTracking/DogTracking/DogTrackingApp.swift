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
    @Published private(set) var badgesDisabled = false
    @Published private(set) var requesting = false
    @Published private(set) var issue: String?
    @Published var destination: String?

    @Published private(set) var badgeStatus: String?
    private var badgeRequest = UUID()
    @Published private(set) var lastDecision: String?
    private var latestRequest: String?

    func refresh() {
        center.getNotificationSettings { settings in
            DispatchQueue.main.async {
                self.blocked = settings.authorizationStatus == .denied
                self.badgesDisabled = settings.badgeSetting == .disabled
            }
        }
    }

    func setEnabled(_ value: Bool) {
        issue = nil
        guard value else { save(false); return }
        requesting = true
        center.requestAuthorization(options: [.alert, .sound, .badge]) { allowed, error in
            DispatchQueue.main.async {
                self.requesting = false
                self.save(allowed)
                if error != nil { self.issue = "Could not request notifications. Try again." }
                self.refresh()
            }
        }
    }

    private func save(_ value: Bool) {
        enabled = value
        UserDefaults.standard.set(value, forKey: "hikingMessageAlerts")
    }

    /// iOS 16+ can clear the icon without clearing other channels' alerts.
    func updateBadge(_ count: Int) {
        // Set an absolute count even when iOS also has an alert to present.
        // A read can race the submission callback. Only report the latest write.
        let token = UUID()
        badgeRequest = token
        let prefix = "App badge • \(count) • "
        badgeStatus = prefix + "Submitting"
        center.setBadgeCount(count) { error in
            DispatchQueue.main.async {
                guard self.badgeRequest == token else { return }
                if let error {
                    let failure = error as NSError
                    self.badgeStatus = prefix + "Failed (\(failure.domain) \(failure.code))"
                    self.refresh()
                } else {
                    self.badgeStatus = prefix + "Accepted by iOS"
                }
            }
        }
    }

    /// Called on the BLE main queue. Use the app state at receipt, since a
    /// SwiftUI scene update may still be pending during a background wake.
    func received(chat: ChannelChat, sender: String, text: String,
                  fetching: Bool, backgrounded: Bool, badge: Int) -> Bool {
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
        guard enabled else { lastDecision = prefix + "Alerts off"; return false }
        guard !blocked else { lastDecision = prefix + "Permission denied"; return false }
        guard !fetching else { lastDecision = prefix + "Manual fetch"; return false }
        guard state == .background || (state == .inactive &&
            (backgrounded || !UIApplication.shared.isProtectedDataAvailable)) else {
            lastDecision = prefix + "Skipped outside background"
            return false
        }
        let content = UNMutableNotificationContent()
        content.title = "\(sender) · \(chat.title)"
        content.body = String(text.prefix(180))
        content.sound = .default
        content.badge = NSNumber(value: badge)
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
        return true
    }

    func clear() {
        updateBadge(0)
        center.removeAllPendingNotificationRequests()
        center.removeAllDeliveredNotifications()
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
                self.destination = key
            }
            completionHandler()
        }
    }
}
