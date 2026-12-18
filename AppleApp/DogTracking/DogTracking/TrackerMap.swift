import Combine
import MapKit
import SwiftUI

/// The selected dog and the chosen local source share a map, never a data store.
struct TrackerMap: View {
    @ObservedObject var radio: MeshReceiver
    @ObservedObject var profiles: TrackerProfiles
    @StateObject private var phone = PhoneLocation()
    @Environment(\.scenePhase) private var phase
    @State private var visible = false
    @State private var usePhone = false
    @State private var region = MKCoordinateRegion(
        center: .init(latitude: 0, longitude: 0),
        span: .init(latitudeDelta: 150, longitudeDelta: 350)
    )

    private struct Pin: Identifiable {
        let id: String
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
            result.append(Pin(id: "me-\(owner.latitude)-\(owner.longitude)", coordinate: owner, dog: nil))
        }
        if let reading {
            let state = "\(radio.connected)-\(radio.noFix)-\(radio.reading == nil)"
            let coordinate = CLLocationCoordinate2D(latitude: reading.point.latitude, longitude: reading.point.longitude)
            result.append(Pin(id: "\(state)-\(reading.sender)-\(reading.received.timeIntervalSince1970)",
                              coordinate: coordinate, dog: reading))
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
        VStack(spacing: 8) {
            HStack {
                Text("My position").font(.headline)
                Spacer()
                Button("Fit map", action: fit).disabled(pins.isEmpty)
            }
            Picker("My position", selection: $usePhone) {
                Text("Receiver").tag(false)
                Text("iPhone").tag(true)
            }
            .pickerStyle(.segmented)
            Text(sourceStatus).font(.subheadline)
            if reading == nil {
                Text(radio.tracker == nil ? "Select a dog in Tracking" : "No dog position available")
                    .foregroundColor(.secondary)
            }
            Map(coordinateRegion: $region, annotationItems: pins) { pin in
                MapAnnotation(coordinate: pin.coordinate) {
                    if let dog = pin.dog {
                        dogMarker(dog)
                    } else {
                        Image(systemName: "person.fill")
                            .foregroundColor(.white).padding(7).background(.black, in: Circle())
                            .overlay(Circle().stroke(.white, lineWidth: 2))
                            .accessibilityLabel("My position")
                    }
                }
            }
            .cornerRadius(14)
        }
        .padding()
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
        region = MKCoordinateRegion(
            center: .init(latitude: (a.latitude + b.latitude) / 2, longitude: longitude),
            span: .init(latitudeDelta: min(170, max(0.003, abs(a.latitude - b.latitude) * 2.6)),
                        longitudeDelta: min(359, max(0.003, abs(dx) * 2)))
        )
    }
}
