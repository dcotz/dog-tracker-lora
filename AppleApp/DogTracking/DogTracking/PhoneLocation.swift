import Combine
import CoreLocation
import Foundation

/// One immutable preview for both packets. Freeze the coordinates while the user
/// reads the prompt, then reject an expired preview rather than silently replacing it.
struct SharedFix {
    let latitude: Int32
    let longitude: Int32
    let timestamp: Date
    let accuracy: Double?
    let fromPhone: Bool

    init?(_ location: CLLocation) {
        guard CLLocationCoordinate2DIsValid(location.coordinate),
              location.horizontalAccuracy.isFinite, location.horizontalAccuracy >= 0,
              (1...Double(UInt32.max)).contains(location.timestamp.timeIntervalSince1970) else { return nil }
        latitude = Int32((location.coordinate.latitude * 1e7).rounded())
        longitude = Int32((location.coordinate.longitude * 1e7).rounded())
        timestamp = location.timestamp
        fromPhone = true
        accuracy = location.horizontalAccuracy
        guard latitude != 0 || longitude != 0 else { return nil }
    }

    // Receiver timestamps must be actual fix times, never the time we opened the sheet.
    init?(receiver: TrackerPosition, timestamp: Date?) {
        guard let timestamp, (1...Double(UInt32.max)).contains(timestamp.timeIntervalSince1970),
              CLLocationCoordinate2DIsValid(receiver.coordinate) else { return nil }
        latitude = Int32((receiver.latitude * 1e7).rounded())
        longitude = Int32((receiver.longitude * 1e7).rounded())
        self.timestamp = timestamp
        fromPhone = false
        accuracy = nil
    }

    var recent: Bool { abs(timestamp.timeIntervalSinceNow) < 30 }

    func message(assistance: Bool) -> String {
        let coordinates = String(format: "%.7f,%.7f", locale: Locale(identifier: "en_US_POSIX"),
                                 Double(latitude) / 1e7, Double(longitude) / 1e7)
        let title = assistance ? "I need assistance. Please reply." : "My position"
        let time = ISO8601DateFormatter().string(from: timestamp)
        return "\(title)\n\(coordinates)\nFix: \(time)\nhttps://maps.google.com/?q=\(coordinates)"
    }
}

/// Shared location stream. Only an explicit phone-source hike continues while locked.
final class PhoneLocation: NSObject, ObservableObject, CLLocationManagerDelegate {
    private let manager = CLLocationManager()
    // Use Core Location callbacks for locked-screen work. UI timers can be suspended.
    var hikingFix: ((SharedFix) -> Void)?
    var hikingFailure: (() -> Void)?
    private var requested = false
    private var wantsCompass = false
    // Separate subjects keep high-rate heading updates out of the parent tab view.
    let compassSample = CurrentValueSubject<CLHeading?, Never>(nil)
    private func clearHeading() {
        compassSample.send(nil)
        heading.send(nil)
    }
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

    func setActive(_ active: Bool, compass: Bool, continuousHeading: Bool = false, hiking: Bool = false) {
        let background = active && hiking
        if manager.allowsBackgroundLocationUpdates != background {
            manager.activityType = background ? .fitness : .other
            manager.pausesLocationUpdatesAutomatically = !background
            manager.showsBackgroundLocationIndicator = background
            manager.allowsBackgroundLocationUpdates = background
        }
        manager.headingFilter = continuousHeading ? kCLHeadingFilterNone : 2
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
            clearHeading()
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
            clearHeading()
            manager.stopUpdatingLocation()
            fix = nil
            if manager.allowsBackgroundLocationUpdates { hikingFailure?() }
            status = "Location unavailable • Check Location Services in Settings"
        }
    }

    private func updateCompass() {
        if wantsCompass && CLLocationManager.headingAvailable() &&
            (manager.authorizationStatus == .authorizedWhenInUse || manager.authorizationStatus == .authorizedAlways) {
            manager.startUpdatingHeading()
        } else {
            manager.stopUpdatingHeading()
            clearHeading()
        }
    }

    func locationManager(_ manager: CLLocationManager, didUpdateHeading sample: CLHeading) {
        guard wantsCompass else { return }
        guard sample.headingAccuracy >= 0 else {
            clearHeading()
            return
        }
        compassSample.send(sample)
        // MapKit uses true north. Magnetic north is the best estimate until a fix is available.
        let degrees = sample.trueHeading >= 0 ? sample.trueHeading : sample.magneticHeading
        heading.send((0..<360).contains(degrees) ? degrees : nil)
    }

    func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        // Core Location can deliver a cached sample immediately after starting.
        guard requested, let sample = locations.last, sample.horizontalAccuracy >= 0,
              CLLocationCoordinate2DIsValid(sample.coordinate),
              abs(sample.timestamp.timeIntervalSinceNow) < 30 else { return }
        // A delayed callback must not move the navigation origin backwards.
        if let previous = fix, sample.timestamp < previous.timestamp { return }
        fix = sample
        if manager.allowsBackgroundLocationUpdates, let point = SharedFix(sample) {
            hikingFix?(point)
        }
        status = "iPhone • ±\(Int(sample.horizontalAccuracy.rounded(.up))) m"
    }

    func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) {
        guard requested else { return }
        if (error as? CLError)?.code == .headingFailure {
            clearHeading()
            return
        }
        fix = nil
        status = error.localizedDescription
    }
}
