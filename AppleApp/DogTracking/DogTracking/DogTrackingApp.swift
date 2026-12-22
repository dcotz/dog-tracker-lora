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
        enabled = value
        UserDefaults.standard.set(value, forKey: "hikingMessageAlerts")
    }

    func post(chat: ChannelChat, sender: String, text: String) {
        guard enabled, !blocked else { return }
        let content = UNMutableNotificationContent()
        content.title = "\(sender) · \(chat.title)"
        content.body = String(text.prefix(180))
        content.sound = .default
        content.threadIdentifier = chat.historyKey
        let request = UNNotificationRequest(identifier: UUID().uuidString, content: content, trigger: nil)
        center.add(request) { error in
            if error != nil {
                DispatchQueue.main.async { self.issue = "Message alert failed. Check Messages." }
            }
        }
    }

    func clear() {
        center.removeAllPendingNotificationRequests()
        center.removeAllDeliveredNotifications()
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
