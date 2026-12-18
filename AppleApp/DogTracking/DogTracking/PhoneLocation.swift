import Combine
import CoreLocation
import Foundation

/// Foreground location for the visible map. Never persist or transmit these fixes.
final class PhoneLocation: NSObject, ObservableObject, CLLocationManagerDelegate {
    private let manager = CLLocationManager()
    private var requested = false
    @Published private(set) var fix: CLLocation?
    @Published private(set) var status = "Waiting for iPhone location"

    override init() {
        super.init()
        manager.delegate = self
        manager.desiredAccuracy = kCLLocationAccuracyBest
    }

    func expireOldFix() {
        guard let fix, abs(fix.timestamp.timeIntervalSinceNow) >= 30 else { return }
        self.fix = nil
        status = "Waiting for a recent iPhone location"
    }

    func setActive(_ active: Bool) {
        requested = active
        if active {
            updateAuthorization()
        } else {
            manager.stopUpdatingLocation()
            fix = nil
        }
    }

    func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
        if requested { updateAuthorization() }
    }

    private func updateAuthorization() {
        switch manager.authorizationStatus {
        case .notDetermined:
            manager.requestWhenInUseAuthorization()
        case .authorizedWhenInUse, .authorizedAlways:
            status = "Waiting for iPhone location"
            manager.startUpdatingLocation()
        default:
            manager.stopUpdatingLocation()
            fix = nil
            status = "Location unavailable • Check Location Services in Settings"
        }
    }

    func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        // Core Location can deliver a cached sample immediately after starting.
        guard requested, let sample = locations.last, sample.horizontalAccuracy >= 0,
              CLLocationCoordinate2DIsValid(sample.coordinate),
              abs(sample.timestamp.timeIntervalSinceNow) < 30 else { return }
        fix = sample
        status = "iPhone • ±\(Int(sample.horizontalAccuracy.rounded(.up))) m"
    }

    func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) {
        guard requested else { return }
        fix = nil
        status = error.localizedDescription
    }
}
