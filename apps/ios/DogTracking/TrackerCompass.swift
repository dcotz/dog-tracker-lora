import CoreLocation
import SwiftUI
import UIKit

/// Foreground guidance to a reported point. The phone always supplies orientation.
struct TrackerCompass: View {
    @ObservedObject var radio: MeshReceiver
    @ObservedObject var profiles: TrackerProfiles
    let phone: PhoneLocation
    let reference: PositionReference
    @State private var heading: CLHeading?

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 16) {
                    Menu {
                        ForEach(profiles.items) { profile in
                            Button {
                                radio.select(profile.id)
                            } label: {
                                Label("\(profile.name) · \(TrackerProfile.label(profile.id))",
                                      systemImage: profile.kind.symbol)
                            }
                            .disabled(profile.id == radio.localID)
                        }
                    } label: {
                        HStack {
                            if let profile = profiles.profile(for: radio.tracker) {
                                Image(systemName: profile.kind.symbol).foregroundColor(profile.tint.color)
                                Text(profile.name)
                            } else {
                                Text("Choose a profile")
                            }
                            Spacer()
                            Image(systemName: "chevron.up.chevron.down")
                        }.font(.title2.bold()).padding(.vertical, 6)
                    }
                    .disabled(profiles.items.isEmpty)

                    if let profile = profiles.profile(for: radio.tracker) {
                        TimelineView(.periodic(from: .now, by: 1)) { tick in
                            guidance(profile, now: tick.date)
                        }
                    } else {
                        Text(profiles.items.isEmpty ? "Add a profile in Tracking." : "Choose a target above.")
                    }
                    Divider()
                    Text("From \(reference.name)").font(.headline)
                    Text(reference.detail).foregroundColor(.secondary)
                }
                .multilineTextAlignment(.center)
                .padding()
            }
            .navigationTitle("Compass")
            .navigationBarTitleDisplayMode(.inline)
        }
        .onReceive(phone.compassSample) { heading = $0 }
    }

    @ViewBuilder
    private func guidance(_ profile: TrackerProfile, now: Date) -> some View {
        let live = radio.reading.flatMap { $0.sender == profile.id ? $0 : nil }
        if let reading = live ?? profile.last {
            let age = max(0, Int(now.timeIntervalSince(reading.received)))
            let state = !radio.connected ? "Disconnected · Last known" :
                radio.noFix ? "No fix · Last known" : live == nil ? "Saved" : "Received"
            let warning = reading.warning(at: now)
            let caution = !radio.connected || radio.noFix || live == nil || warning != nil
            Text("\(state) \(ElapsedAge.label(age)) ago")
                .font(.headline).foregroundColor(caution ? .orange : .primary)
            if let warning { Text("Target • " + warning).foregroundColor(.orange) }
            if !reference.usePhone, radio.handheld != nil,
               let warning = ReportTiming.originWarning(radio.handheld?.timestamp, at: now) {
                Text("Origin • " + warning).foregroundColor(.orange)
            }
            if let origin = reference.point {
                let target = reading.point
                let bearing = Self.bearing(from: origin.coordinate, to: target.coordinate)
                Text(PositionReference.distance(origin.coordinate, target.coordinate))
                    .font(.system(size: 50, weight: .bold, design: .rounded))
                    .monospacedDigit().minimumScaleFactor(0.5).lineLimit(1)
                if let bearing {
                    dial(bearing: bearing, now: now, arrowColor: Self.arrowColor(for: profile))
                    Text(Self.direction(bearing)).font(.title2.bold()).monospacedDigit()
                } else {
                    Text("No distinct direction to this point.")
                }
                LabeledContent("Height difference",
                               value: PositionReference.height(target, from: origin))
            } else {
                Text("Waiting for \(reference.name) position").font(.title3.bold())
            }
            if !profile.shownOnMap { Text("Hidden on Map").font(.caption) }
        } else {
            Text("No position received for \(profile.name)").font(.headline)
        }
    }

    nonisolated static func arrowColor(for profile: TrackerProfile) -> Color { profile.tint.color }

    nonisolated static func usableHeading(_ degrees: Double, accuracy: Double, timestamp: Date, now: Date) -> Bool {
        (0..<360).contains(degrees) && (0...30).contains(accuracy) &&
            abs(now.timeIntervalSince(timestamp)) < 10
    }

    @ViewBuilder
    private func dial(bearing: Double, now: Date, arrowColor: Color) -> some View {
        // Never subtract a magnetic heading from a true geographic bearing.
        if let heading, Self.usableHeading(heading.trueHeading, accuracy: heading.headingAccuracy,
                                           timestamp: heading.timestamp, now: now) {
            let rotation = Double(UIScreen.main.portraitUpAngle + .pi / 2) * 180 / .pi
            let facing = heading.trueHeading + rotation
            ZStack {
                Circle().stroke(Color.secondary.opacity(0.25), lineWidth: 2)
                ForEach(0..<36, id: \.self) { tick in
                    Capsule().fill(Color.secondary)
                        .frame(width: 2, height: tick % 9 == 0 ? 14 : 6)
                        .offset(y: -108)
                        .rotationEffect(.degrees(Double(tick * 10) - facing))
                }
                Image(systemName: "location.north.fill")
                    .resizable().scaledToFit().frame(width: 130, height: 154)
                    .foregroundColor(arrowColor)
                    .rotationEffect(.degrees(bearing - facing))
                Image(systemName: "arrowtriangle.down.fill").offset(y: -122)
            }
            .frame(width: 240, height: 240)
            .padding(.vertical, 6)
            .accessibilityHidden(true)
            Text("Turn until the arrow points up").font(.subheadline)
        } else {
            Image(systemName: "location.slash").font(.largeTitle).foregroundColor(.secondary)
            Text("True heading unavailable or uncertain. Hold the phone flat, away from magnets.")
            if phone.fix == nil { Text(phone.status).font(.caption) }
        }
    }

    /// Initial great-circle bearing clockwise from true north. Coincident and
    /// antipodal points have no unique direction.
    nonisolated static func bearing(from a: CLLocationCoordinate2D, to b: CLLocationCoordinate2D) -> Double? {
        let radians = Double.pi / 180
        let start = a.latitude * radians
        let end = b.latitude * radians
        let delta = (b.longitude - a.longitude) * radians
        let east = sin(delta) * cos(end)
        let north = cos(start) * sin(end) - sin(start) * cos(end) * cos(delta)
        guard hypot(east, north) > 1e-7 else { return nil }
        return (atan2(east, north) / radians + 360).truncatingRemainder(dividingBy: 360)
    }

    nonisolated static func direction(_ bearing: Double) -> String {
        let labels = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
        let index = Int((bearing / 45).rounded()) % labels.count
        return "\(labels[index]) · \(Int(bearing.rounded()) % 360)° true"
    }
}
