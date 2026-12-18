import Combine
import MapKit
import SwiftUI
import UIKit

/// The selected dog and the chosen local source share a map, never a data store.
struct TrackerMap: View {
    @ObservedObject var radio: MeshReceiver
    @ObservedObject var profiles: TrackerProfiles
    @StateObject private var phone = PhoneLocation()
    @Environment(\.scenePhase) private var phase
    @State private var visible = false
    @State private var usePhone = false
    @State private var hybrid = false
    @State private var fitRequest = 0
    @State private var region = MKCoordinateRegion(
        center: .init(latitude: 0, longitude: 0),
        span: .init(latitudeDelta: 150, longitudeDelta: 350)
    )

    private struct Pin {
        let coordinate: CLLocationCoordinate2D
        let dog: MeshReceiver.Reading?
    }

    private var profile: TrackerProfile? { profiles.profile(for: radio.tracker) }
    private var reading: MeshReceiver.Reading? { radio.reading ?? profile?.last }
    private var owner: CLLocationCoordinate2D? {
        if usePhone { return phone.fix?.coordinate }
        guard radio.connected, let point = radio.handheld?.point else { return nil }
        return .init(latitude: point.latitude, longitude: point.longitude)
    }

    private var pins: [Pin] {
        var result = [Pin]()
        if let owner {
            result.append(Pin(coordinate: owner, dog: nil))
        }
        if let reading {
            let coordinate = CLLocationCoordinate2D(latitude: reading.point.latitude, longitude: reading.point.longitude)
            result.append(Pin(coordinate: coordinate, dog: reading))
        }
        return result
    }

    private var sourceStatus: String {
        if usePhone { return phone.status }
        guard radio.connected else { return "Receiver disconnected" }
        guard let handheld = radio.handheld else { return "Receiver has no reported position" }
        guard let date = handheld.timestamp else { return "Last receiver position • Fix time unknown" }
        return "Receiver fix • " + date.formatted(date: .abbreviated, time: .standard)
    }

    var body: some View {
        MapSurface(pins: pins, region: region, fitRequest: fitRequest, hybrid: hybrid) { pin in
            if let dog = pin.dog {
                return AnyView(dogMarker(dog))
            }
            return AnyView(Image(systemName: "person.fill")
                .foregroundColor(.white).padding(7).background(.black, in: Circle())
                .overlay(Circle().stroke(.white, lineWidth: 2))
                .accessibilityLabel("My position"))
        }
        // Extend only the tiles under the status bar. Keep controls in the safe area
        // and leave the bottom tab bar and Apple Maps attribution unobstructed.
        .ignoresSafeArea(.container, edges: [.top, .horizontal])
        .overlay(alignment: .topLeading) {
            VStack(alignment: .leading, spacing: 2) {
                Text(sourceStatus)
                if reading == nil {
                    Text(radio.tracker == nil ? "Select a dog in Tracking" : "No dog position available")
                }
            }
            .font(.caption)
            .padding(.horizontal, 10)
            .padding(.vertical, 6)
            .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 12))
            .padding(.trailing, 60)
            .padding(10)
            .allowsHitTesting(false)
        }
        .overlay(alignment: .trailing) {
            VStack(spacing: 4) {
                mapButton(hybrid ? "globe.americas.fill" : "map", label: "Map style") {
                    hybrid.toggle()
                }
                .accessibilityValue(hybrid ? "Hybrid" : "Standard")
                .accessibilityHint("Switch between street and satellite imagery")

                mapButton(usePhone ? "iphone" : "antenna.radiowaves.left.and.right",
                          label: "My position") {
                    usePhone.toggle()
                }
                .accessibilityValue(usePhone ? "iPhone" : "Receiver")
                .accessibilityHint("Switch between receiver and iPhone location")

                mapButton("viewfinder", label: "Fit map", action: fit)
                    .disabled(pins.isEmpty)
                    .opacity(pins.isEmpty ? 0.5 : 1)
            }
            .padding(.trailing, 8)
        }
        .onAppear { visible = true; updatePhone(); fit() }
        .onDisappear { visible = false; updatePhone() }
        .onReceive(Timer.publish(every: 5, on: .main, in: .common).autoconnect()) { _ in
            phone.expireOldFix()
        }
        .onChange(of: phase) { _ in updatePhone() }
        .onChange(of: usePhone) { _ in updatePhone(); fit() }
        .onChange(of: radio.tracker) { _ in fit() }
        // Fit newly available markers without undoing manual pans on every GPS update.
        .onChange(of: pins.count) { _ in fit() }
    }

    /// Keep a full touch target around each compact symbol.
    private func mapButton(_ symbol: String, label: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: symbol)
                .font(.system(size: 17, weight: .semibold))
                .foregroundColor(.primary)
                .frame(width: 36, height: 36)
                .background(.regularMaterial, in: Circle())
                .shadow(color: .black.opacity(0.18), radius: 2, y: 1)
                .frame(width: 44, height: 44)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(Text(label))
    }

    private func updatePhone() {
        phone.setActive(visible && usePhone && phase == .active)
    }

    private func dogMarker(_ dog: MeshReceiver.Reading) -> some View {
        let name = profile?.name ?? TrackerProfile.label(dog.sender)
        let state = !radio.connected ? "Disconnected" : radio.noFix ? "No fix" : radio.reading == nil ? "Saved" : ""
        return Circle().fill(profile?.tint.color ?? .orange)
            .frame(width: 19, height: 19)
            .overlay(Circle().stroke(.white, lineWidth: 2))
            .shadow(radius: 2)
            .overlay(alignment: .bottom) {
                TimelineView(.periodic(from: .now, by: 1)) { tick in
                    let seconds = max(0, Int(tick.date.timeIntervalSince(dog.received)))
                    let age = seconds < 60 ? "\(seconds)s" : "\(seconds / 60)m \(seconds % 60)s"
                    VStack(spacing: 2) {
                        Text(name).bold().lineLimit(1)
                        Text("\(age) ago" + (seconds >= 90 ? " • Stale" : ""))
                        if !state.isEmpty { Text(state) }
                    }
                    .font(.caption).monospacedDigit().foregroundColor(.white)
                    .padding(6).background(.black.opacity(0.85), in: RoundedRectangle(cornerRadius: 9))
                    .fixedSize()
                }
                .offset(y: -24)
            }
    }

    private func fit() {
        let points = pins.map(\.coordinate)
        guard let a = points.first, let b = points.last else { return }
        // Choose the shorter arc across the date line.
        var dx = b.longitude - a.longitude
        if dx > 180 { dx -= 360 }
        if dx < -180 { dx += 360 }
        var longitude = a.longitude + dx / 2
        if longitude > 180 { longitude -= 360 }
        if longitude < -180 { longitude += 360 }
        fitRequest += 1
        region = MKCoordinateRegion(
            center: .init(latitude: (a.latitude + b.latitude) / 2, longitude: longitude),
            span: .init(latitudeDelta: min(170, max(0.003, abs(a.latitude - b.latitude) * 2.6)),
                        longitudeDelta: min(359, max(0.003, abs(dx) * 2)))
        )
    }

    // SwiftUI's mapStyle requires iOS 17. MKMapView supports both styles on iOS 16.
    private struct MapSurface: UIViewRepresentable {
        let pins: [Pin]
        let region: MKCoordinateRegion
        let fitRequest: Int
        let hybrid: Bool
        let marker: (Pin) -> AnyView

        func makeCoordinator() -> Coordinator { Coordinator() }

        func makeUIView(context: Context) -> MKMapView {
            let map = MKMapView()
            map.delegate = context.coordinator
            return map
        }

        func updateUIView(_ map: MKMapView, context: Context) {
            let coordinator = context.coordinator
            let style: MKMapType = hybrid ? .hybrid : .standard
            if map.mapType != style { map.mapType = style }
            // Only explicit fits move the camera. Style and location updates preserve user pans.
            if coordinator.lastFit != fitRequest {
                coordinator.lastFit = fitRequest
                map.setRegion(region, animated: false)
            }
            for isDog in [false, true] {
                guard let pin = pins.first(where: { ($0.dog != nil) == isDog }) else {
                    if let old = coordinator.points.removeValue(forKey: isDog) {
                        map.removeAnnotation(old)
                    }
                    continue
                }
                let point = coordinator.points[isDog] ?? Point()
                point.content = marker(pin)
                point.coordinate = pin.coordinate
                if coordinator.points[isDog] == nil {
                    coordinator.points[isDog] = point
                    map.addAnnotation(point)
                } else if let view = map.view(for: point) as? MarkerView {
                    view.show(point)
                }
            }
        }

        final class Point: MKPointAnnotation {
            var content = AnyView(EmptyView())
        }

        final class MarkerView: MKAnnotationView {
            private var hosted: (UIView & UIContentView)?

            func show(_ point: Point) {
                // Leave space for the age above the dot while anchoring its centre to GPS.
                bounds.size = CGSize(width: 190, height: 180)
                isEnabled = false
                displayPriority = .required
                let configuration = UIHostingConfiguration { point.content }
                    .margins(.all, 0)
                if let hosted {
                    hosted.configuration = configuration
                } else {
                    let view = configuration.makeContentView()
                    view.backgroundColor = .clear
                    view.frame = bounds
                    addSubview(view)
                    hosted = view
                }
            }
        }

        final class Coordinator: NSObject, MKMapViewDelegate {
            var lastFit: Int?
            var points: [Bool: Point] = [:]

            func mapView(_ mapView: MKMapView, viewFor annotation: MKAnnotation) -> MKAnnotationView? {
                guard let point = annotation as? Point else { return nil }
                let view = MarkerView(annotation: point, reuseIdentifier: nil)
                view.show(point)
                return view
            }
        }
    }
}
