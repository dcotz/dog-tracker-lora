import Combine
import MapKit
import SwiftUI
import UIKit

/// Use the same visible pins for markers, framing and the selected distance guide.
struct TrackerMap: View {
    @ObservedObject var radio: MeshReceiver
    @ObservedObject var profiles: TrackerProfiles
    let phone: PhoneLocation
    let reference: PositionReference
    let usePhone: Bool
    @StateObject private var maps = OfflineMaps()
    @State private var choosingArea = false
    @State private var selection = MKMapRect.null
    @State private var hybrid = false
    @State private var tappedProfile: UInt32?
    @State private var fitRequest = 0
    @State private var region = MKCoordinateRegion(
        center: .init(latitude: 0, longitude: 0),
        span: .init(latitudeDelta: 150, longitudeDelta: 350)
    )

    #if DEBUG
    @MainActor private static weak var benchMap: MKMapView?
    @MainActor static var drawnNodeIDs: [UInt32]? {
        guard let map = benchMap, map.window != nil else { return nil }
        return map.annotations.compactMap { ($0 as? MapSurface.Point)?.nodeID }
    }
    #endif

    private struct Pin {
        let coordinate: CLLocationCoordinate2D
        let target: MeshReceiver.Reading?
        var id: UInt32? { target?.sender } // nil is reserved for the owner.
    }

    private var pins: [Pin] {
        var result = [Pin]()
        if let owner = reference.point?.coordinate {
            result.append(Pin(coordinate: owner, target: nil))
        }
        for profile in profiles.items where profile.shownOnMap {
            let live = radio.reading.flatMap { $0.sender == profile.id ? $0 : nil }
            guard let reading = live ?? profile.last else { continue }
            result.append(Pin(coordinate: reading.point.coordinate, target: reading))
        }
        return result
    }

    var body: some View {
        MapSurface(pins: pins, region: region, fitRequest: fitRequest, hybrid: hybrid,
                   maps: maps, offline: maps.active, usePhone: usePhone, phone: phone,
                   selected: radio.tracker, selectProfile: { id in
                       guard id != radio.tracker, id != radio.localID else { return }
                       tappedProfile = id
                       radio.select(id)
                   }) { pin in
            if let target = pin.target {
                return AnyView(profileMarker(target))
            }
            return AnyView(ownerMarker)
        }
        // Extend only the tiles under the status bar. Keep controls in the safe area
        // and leave the bottom tab bar and Apple Maps attribution unobstructed.
        .ignoresSafeArea(.container, edges: [.top, .horizontal])
        .overlay(alignment: .topLeading) {
            VStack(alignment: .leading, spacing: 2) {
                Label(radio.connected ? "Handheld connected" :
                        (radio.receiverName == nil ? "Handheld offline" : "Handheld connecting…"),
                      systemImage: radio.connected ? "checkmark.circle.fill" : "antenna.radiowaves.left.and.right")
                    .font(.caption2.bold())
                TimelineView(.periodic(from: .now, by: 1)) { tick in
                    VStack(alignment: .leading, spacing: 2) {
                        if radio.hiking {
                            let health = HikingHealth(radio: radio, phoneFix: phone.fix?.timestamp, now: tick.date)
                            Label(health.title + (usePhone ? " • iPhone GPS" : " • Receiver GPS"), systemImage: health.degraded ? "exclamationmark.triangle" : "figure.hiking")
                                .font(.caption.bold()).foregroundColor(health.degraded ? .orange : .primary)
                        }
                        if !usePhone, radio.handheld != nil,
                           let warning = ReportTiming.originWarning(radio.handheld?.timestamp, at: tick.date) {
                            Text(warning).foregroundColor(.orange)
                        }
                    }
                }
                if maps.enabled { Text("Offline map • Grey outside saved area").bold() }
                Text(usePhone ? reference.detail : "Receiver • " + reference.detail)
                if !pins.contains(where: { $0.target != nil }) {
                    if profiles.items.isEmpty {
                        Text("Add a profile in Tracking")
                    } else if profiles.items.contains(where: { $0.shownOnMap }) {
                        Text("Waiting for positions")
                    } else {
                        Text("All profiles hidden • Show in Status")
                    }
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
                if maps.enabled {
                    mapButton("network", label: "Return to online maps") {
                        Task { await maps.select(false) }
                    }
                } else {
                    mapButton(hybrid ? "globe.americas.fill" : "map", label: "Map style") {
                        hybrid.toggle()
                    }
                    .accessibilityValue(hybrid ? "Hybrid" : "Standard")
                    .accessibilityHint("Switch between street and satellite imagery")
                }

                mapButton("viewfinder", label: "Fit map", action: fit)
                    .disabled(pins.isEmpty)
                    .opacity(pins.isEmpty ? 0.5 : 1)
            }
            .padding(.trailing, 8)
        }
        .overlay(alignment: .bottomLeading) {
            HStack(spacing: 4) {
                mapButton(maps.enabled ? "checkmark.circle.fill" : "arrow.down.circle",
                          label: "Offline map") {
                    guard let map = maps.map else { return }
                    selection = map.visibleMapRect
                    choosingArea = true
                }
                if maps.busy {
                    ProgressView()
                } else if maps.enabled {
                    Link("© OpenStreetMap contributors", destination: URL(string: "https://www.openstreetmap.org/copyright")!)
                        .font(.caption2).padding(5).background(.regularMaterial, in: Capsule())
                } else if maps.message != nil {
                    Text("Check offline map").font(.caption).background(.regularMaterial)
                }
            }
            .padding(.leading, 8)
            .padding(.bottom, 32)
        }
        .sheet(isPresented: $choosingArea) {
            OfflineMapSheet(maps: maps, selection: selection)
        }
        .task { await maps.restore() }
        .onAppear { if !maps.enabled { fit() } }
        .onChange(of: usePhone) { _ in fit() }
        .onChange(of: radio.tracker) { id in
            // A map tap should preserve the current zoom, unlike a change in Tracking.
            if tappedProfile == nil || tappedProfile != id { fit() }
            tappedProfile = nil
        }
        // Fit newly available markers without undoing manual pans on every GPS update.
        .onChange(of: pins.map(\.id)) { _ in if !maps.enabled { fit() } }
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


    private var ownerMarker: some View {
        let label = usePhone ? "iPhone" : (radio.receiverName ?? "Receiver")
        return Image(systemName: "person.fill")
            .foregroundColor(.white).padding(7).background(.black, in: Circle())
            .overlay(Circle().stroke(.white, lineWidth: 2))
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(Text("My position, \(label)"))
    }

    private func profileMarker(_ target: MeshReceiver.Reading) -> some View {
        let profile = profiles.profile(for: target.sender)
        let name = profile?.name ?? TrackerProfile.label(target.sender)
        let state = !radio.connected ? "Disconnected" :
            target.sender != radio.tracker ? "Saved" : radio.noFix ? "No fix" : radio.reading == nil ? "Saved" : ""
        let kind = profile?.kind ?? .dog
        let diameter: CGFloat = 25
        return Circle().fill(profile?.tint.color ?? .orange)
            .frame(width: diameter, height: diameter)
            .overlay {
                Image(systemName: kind.symbol)
                    .font(.system(size: 13, weight: .bold))
                    .foregroundColor(.white)
            }
            .overlay(Circle().stroke(.white, lineWidth: 2))
            .shadow(radius: 2)
            .overlay(alignment: .bottom) {
                TimelineView(.periodic(from: .now, by: 1)) { tick in
                    let seconds = max(0, Int(tick.date.timeIntervalSince(target.received)))
                    let age = ElapsedAge.label(seconds)
                    VStack(spacing: 2) {
                        Text(name).bold().lineLimit(1)
                        Text("\(age) ago")
                        if let warning = target.warning(at: tick.date) {
                            Text(warning).foregroundColor(.orange)
                        }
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
        guard let first = points.first else { return }
        // Unwrap around one marker so nearby markers across the date line stay together.
        var south = first.latitude, north = first.latitude
        var west = first.longitude, east = first.longitude
        for point in points.dropFirst() {
            south = min(south, point.latitude)
            north = max(north, point.latitude)
            var x = point.longitude
            if x - first.longitude > 180 { x -= 360 }
            if x - first.longitude < -180 { x += 360 }
            west = min(west, x)
            east = max(east, x)
        }
        var longitude = (west + east) / 2
        if longitude > 180 { longitude -= 360 }
        if longitude < -180 { longitude += 360 }
        fitRequest += 1
        region = MKCoordinateRegion(
            center: .init(latitude: (south + north) / 2, longitude: longitude),
            span: .init(latitudeDelta: min(170, max(0.003, (north - south) * 2.6)),
                        longitudeDelta: min(359, max(0.003, (east - west) * 2)))
        )
    }

    // SwiftUI's mapStyle requires iOS 17. MKMapView supports both styles on iOS 16.
    private struct MapSurface: UIViewRepresentable {
        let pins: [Pin]
        let region: MKCoordinateRegion
        let fitRequest: Int
        let hybrid: Bool
        let maps: OfflineMaps
        let offline: WalkOverlay?
        let usePhone: Bool
        let phone: PhoneLocation
        let selected: UInt32?
        let selectProfile: (UInt32) -> Void
        let marker: (Pin) -> AnyView

        func makeCoordinator() -> Coordinator { Coordinator() }

        func makeUIView(context: Context) -> MKMapView {
            let map = MKMapView()
            #if DEBUG
            TrackerMap.benchMap = map
            #endif
            maps.map = map
            let coordinator = context.coordinator
            map.delegate = coordinator
            let tap = UITapGestureRecognizer(target: coordinator, action: #selector(Coordinator.pickProfile(_:)))
            tap.cancelsTouchesInView = false
            tap.delegate = coordinator
            map.addGestureRecognizer(tap)
            let guide = coordinator.guide
            guide.frame = map.bounds
            guide.autoresizingMask = [.flexibleWidth, .flexibleHeight]
            guide.contentMode = .redraw
            guide.isOpaque = false
            guide.backgroundColor = .clear
            guide.isUserInteractionEnabled = false
            map.addSubview(guide)
            coordinator.compass = phone.heading.sink { [weak guide] degrees in
                guide?.heading = degrees
                guide?.setNeedsDisplay()
            }
            return map
        }

        func updateUIView(_ map: MKMapView, context: Context) {
            let coordinator = context.coordinator
            coordinator.selectProfile = selectProfile
            coordinator.guide.update(pins: pins, usePhone: usePhone, selected: selected)
            if coordinator.layer !== offline {
                if let previous = coordinator.layer { map.removeOverlay(previous) }
                coordinator.layer = offline
                if let offline { map.addOverlay(offline, level: .aboveLabels) }
            }
            let style: MKMapType = hybrid && offline == nil ? .hybrid : .standard
            if map.mapType != style { map.mapType = style }
            // Only explicit fits move the camera. Style and location updates preserve user pans.
            if coordinator.lastFit != fitRequest {
                coordinator.lastFit = fitRequest
                map.setRegion(region, animated: false)
            }
            let current = Set(pins.map(\.id))
            for id in Array(coordinator.points.keys) where !current.contains(id) {
                if let old = coordinator.points.removeValue(forKey: id) { map.removeAnnotation(old) }
            }
            for pin in pins {
                let point = coordinator.points[pin.id] ?? Point()
                #if DEBUG
                point.nodeID = pin.id
                #endif
                point.content = marker(pin)
                point.coordinate = pin.coordinate
                if coordinator.points[pin.id] == nil {
                    coordinator.points[pin.id] = point
                    map.addAnnotation(point)
                } else if let view = map.view(for: point) as? MarkerView {
                    view.show(point)
                }
            }
        }

        final class Point: MKPointAnnotation {
            #if DEBUG
            var nodeID: UInt32?
            #endif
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

        // Draw in screen points so dots and compass stay legible at every map zoom.
        final class Guide: UIView {
            var heading: CLLocationDirection?
            private var showHeading = false
            private var owner: CLLocationCoordinate2D?
            private var target: CLLocationCoordinate2D?
            private var distance = ""

            func update(pins: [Pin], usePhone: Bool, selected: UInt32?) {
                owner = pins.first { $0.target == nil }?.coordinate
                target = pins.first { $0.target != nil && $0.id == selected }?.coordinate
                showHeading = usePhone
                if let owner, let target {
                    distance = PositionReference.distance(owner, target)
                }
                setNeedsDisplay()
            }

            override func draw(_ rect: CGRect) {
                guard let map = superview as? MKMapView, let owner else { return }
                let start = map.convert(owner, toPointTo: self)
                guard start.x.isFinite, start.y.isFinite else { return }
                if showHeading, let heading {
                    // The compass measures the phone's physical top. Account for the
                    // screen's rotation relative to portrait and the map camera's bearing.
                    let angle = CGFloat(heading - map.camera.heading) * .pi / 180 + (window?.screen.portraitUpAngle ?? -.pi / 2)
                    let cone = UIBezierPath()
                    cone.move(to: start)
                    cone.addArc(withCenter: start, radius: 78, startAngle: angle - .pi / 6,
                                endAngle: angle + .pi / 6, clockwise: true)
                    cone.close()
                    UIColor.systemBlue.withAlphaComponent(0.32).setFill()
                    cone.fill()
                }
                guard let target else { return }
                let end = map.convert(target, toPointTo: self)
                guard end.x.isFinite, end.y.isFinite else { return }
                let dx = end.x - start.x
                let dy = end.y - start.y
                let length = hypot(dx, dy)
                if length > 30 {
                    // Leave the two icons clear of the line.
                    let path = UIBezierPath()
                    path.move(to: CGPoint(x: start.x + 19 * dx / length, y: start.y + 19 * dy / length))
                    path.addLine(to: CGPoint(x: end.x - 11 * dx / length, y: end.y - 11 * dy / length))
                    path.lineCapStyle = .round
                    path.setLineDash([0.1, 6], count: 2, phase: 0)
                    path.lineWidth = 3.5
                    UIColor.white.setStroke()
                    path.stroke()
                    path.lineWidth = 2
                    UIColor.black.setStroke()
                    path.stroke()
                }
                drawDistance(from: start, to: end)
            }

            private func drawDistance(from a: CGPoint, to b: CGPoint) {
                let attributes: [NSAttributedString.Key: Any] = [
                    .font: UIFont.monospacedDigitSystemFont(ofSize: 12, weight: .semibold),
                    .foregroundColor: UIColor.white
                ]
                let text = distance as NSString
                let size = text.size(withAttributes: attributes)
                var label = CGRect(x: (a.x + b.x - size.width) / 2,
                                   y: (a.y + b.y - size.height) / 2,
                                   width: size.width, height: size.height)
                // Nearby fixes and a vertical line can put the label over the target age.
                let targetBadge = CGRect(x: b.x - 95, y: b.y - 90, width: 190, height: 105)
                let person = CGRect(x: a.x - 22, y: a.y - 22, width: 44, height: 44)
                let box = label.insetBy(dx: -6, dy: -4)
                if box.intersects(targetBadge) || box.intersects(person) {
                    let lower = max(a.y, b.y) + 25
                    label.origin.y = lower + size.height + 8 < bounds.maxY
                        ? lower : min(a.y - 65, b.y - 95) - size.height
                }
                UIColor.black.withAlphaComponent(0.82).setFill()
                UIBezierPath(roundedRect: label.insetBy(dx: -6, dy: -4), cornerRadius: 7).fill()
                text.draw(in: label, withAttributes: attributes)
            }
        }

        final class Coordinator: NSObject, MKMapViewDelegate, UIGestureRecognizerDelegate {
            var selectProfile: ((UInt32) -> Void)?

            func gestureRecognizer(_ gestureRecognizer: UIGestureRecognizer,
                                   shouldRecognizeSimultaneouslyWith other: UIGestureRecognizer) -> Bool {
                true
            }

            @objc func pickProfile(_ tap: UITapGestureRecognizer) {
                guard let map = tap.view as? MKMapView else { return }
                let location = tap.location(in: map)
                // Annotation views include a large transparent area for the age.
                // Hit-test the nearest visible icon instead, excluding our own pin.
                var closest: UInt32?
                var radius: CGFloat = 22
                for (key, point) in points {
                    guard let id = key, let view = map.view(for: point), !view.isHidden else { continue }
                    let center = map.convert(point.coordinate, toPointTo: map)
                    let distance = hypot(center.x - location.x, center.y - location.y)
                    if distance <= radius {
                        closest = id
                        radius = distance
                    }
                }
                if let closest { selectProfile?(closest) }
            }

            let guide = Guide()
            var compass: AnyCancellable?

            func mapViewDidChangeVisibleRegion(_ mapView: MKMapView) {
                guide.setNeedsDisplay()
            }

            var layer: WalkOverlay?

            func mapView(_ mapView: MKMapView, rendererFor overlay: MKOverlay) -> MKOverlayRenderer {
                if overlay is WalkOverlay { return WalkRenderer(overlay: overlay) }
                return MKOverlayRenderer(overlay: overlay)
            }

            var lastFit: Int?
            var points: [UInt32?: Point] = [:]

            func mapView(_ mapView: MKMapView, viewFor annotation: MKAnnotation) -> MKAnnotationView? {
                guard let point = annotation as? Point else { return nil }
                let view = MarkerView(annotation: point, reuseIdentifier: nil)
                view.show(point)
                return view
            }
        }
    }
}

// Core Location reports heading for the portrait top edge. Both overlays need
// the current screen's up vector in that fixed coordinate space.
extension UIScreen {
    var portraitUpAngle: CGFloat {
        let origin = coordinateSpace.convert(CGPoint.zero, to: fixedCoordinateSpace)
        let up = coordinateSpace.convert(CGPoint(x: 0, y: -1), to: fixedCoordinateSpace)
        return atan2(up.y - origin.y, up.x - origin.x)
    }
}
