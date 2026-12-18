import SwiftUI

// Keep this launch check independent of radio hardware and network permissions.
@main
struct DogTrackingApp: App {
    var body: some Scene {
        WindowGroup {
            Text("Dog Tracking")
                .font(.title)
                .padding()
        }
    }
}
