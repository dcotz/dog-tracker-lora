import Combine
import CoreLocation
import Foundation

/// Foreground location for Map and Status. Never persist or transmit these fixes.
final class PhoneLocation: NSObject, ObservableObject, CLLocationManagerDelegate {
    private let manager = CLLocationManager()
    private var requested = false
    private var wantsCompass = false
    // Only the map overlay consumes compass changes. Avoid rebuilding every annotation.
    let heading = CurrentValueSubject<CLLocationDirection?, Never>(nil)
    @Published private(set) var fix: CLLocation?
    @Published private(set) var status = "Waiting for iPhone location"

    override init() {
        super.init()
        manager.headingFilter = 2
        manager.delegate = self
        manager.desiredAccuracy = kCLLocationAccuracyBest
    }

    func expireOldFix() {
        guard let fix, abs(fix.timestamp.timeIntervalSinceNow) >= 30 else { return }
        self.fix = nil
        status = "Waiting for a recent iPhone location"
    }

    func setActive(_ active: Bool, compass: Bool) {
        wantsCompass = active && compass
        if requested == active {
            updateCompass()
            return
        }
        requested = active
        if active {
            updateAuthorization()
        } else {
            manager.stopUpdatingHeading()
            heading.send(nil)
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
            updateCompass()
        default:
            manager.stopUpdatingHeading()
            heading.send(nil)
            manager.stopUpdatingLocation()
            fix = nil
            status = "Location unavailable • Check Location Services in Settings"
        }
    }

    private func updateCompass() {
        if wantsCompass && CLLocationManager.headingAvailable() &&
            (manager.authorizationStatus == .authorizedWhenInUse || manager.authorizationStatus == .authorizedAlways) {
            manager.startUpdatingHeading()
        } else {
            manager.stopUpdatingHeading()
            heading.send(nil)
        }
    }

    func locationManager(_ manager: CLLocationManager, didUpdateHeading sample: CLHeading) {
        guard wantsCompass else { return }
        guard sample.headingAccuracy >= 0 else {
            heading.send(nil)
            return
        }
        // MapKit uses true north. Magnetic north is the best estimate until a fix is available.
        let degrees = sample.trueHeading >= 0 ? sample.trueHeading : sample.magneticHeading
        heading.send((0..<360).contains(degrees) ? degrees : nil)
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
        if (error as? CLError)?.code == .headingFailure {
            heading.send(nil)
            return
        }
        fix = nil
        status = error.localizedDescription
    }
}
