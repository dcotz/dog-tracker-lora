import CoreLocation
import SwiftUI

extension TrackerPosition {
    var coordinate: CLLocationCoordinate2D {
        CLLocationCoordinate2D(latitude: latitude, longitude: longitude)
    }

    /// Both heights must come from the displayed fixes and the same vertical datum.
    func difference(from origin: TrackerPosition) -> Double? {
        if let msl, let base = origin.msl { return msl - base }
        if let ellipsoid, let base = origin.ellipsoid { return ellipsoid - base }
        return nil
    }
}

/// One snapshot for Map, Compass and Status. An unavailable source never selects the other one.
struct PositionReference {
    let usePhone: Bool
    var name: String { usePhone ? "iPhone" : "Receiver" }
    let detail: String
    let point: TrackerPosition?

    init(usePhone: Bool, phone: PhoneLocation, radio: MeshReceiver) {
        self.usePhone = usePhone
        if usePhone {
            detail = phone.status
            point = phone.fix.map { fix in
                let valid = fix.verticalAccuracy.isFinite && fix.verticalAccuracy > 0
                return TrackerPosition(latitude: fix.coordinate.latitude, longitude: fix.coordinate.longitude,
                                       msl: valid && fix.altitude.isFinite ? fix.altitude : nil,
                                       ellipsoid: valid && fix.ellipsoidalAltitude.isFinite ? fix.ellipsoidalAltitude : nil)
            }
        } else {
            let handheld = radio.connected ? radio.handheld : nil
            point = handheld?.point
            if !radio.connected {
                detail = "Handheld offline"
            } else if handheld == nil {
                detail = "Receiver has no reported position"
            } else if let date = handheld?.timestamp {
                detail = "Last receiver fix • " + date.formatted(date: .abbreviated, time: .standard)
            } else {
                detail = "Last receiver position • Fix time unknown"
            }
        }
    }

    static func height(_ point: TrackerPosition?, from origin: TrackerPosition?) -> String {
        guard let origin, let metres = point?.difference(from: origin) else { return "Unavailable" }
        let rounded = metres.rounded()
        if rounded == 0 { return "0 m" }
        return String(format: "%+.0f m", rounded) + (rounded > 0 ? " above" : " below")
    }

    static func distance(_ a: CLLocationCoordinate2D, _ b: CLLocationCoordinate2D) -> String {
        let metres = CLLocation(latitude: a.latitude, longitude: a.longitude)
            .distance(from: CLLocation(latitude: b.latitude, longitude: b.longitude))
        return metres < 1000 ? String(format: "%.0f m", metres)
            : String(format: "%.2f km", metres / 1000)
    }
}

/// A profile stays visible even before its first report or when the handheld is off.
struct TrackerStatus: View {
    @ObservedObject var radio: MeshReceiver
    @ObservedObject var profiles: TrackerProfiles
    let reference: PositionReference

    var body: some View {
        NavigationStack {
            List {
                if let warning = profiles.warning { Text(warning).foregroundColor(.orange) }
                Section {
                    if profiles.items.isEmpty { Text("Add a profile in Tracking.") }
                    ForEach(profiles.items) { profile in
                        TimelineView(.periodic(from: .now, by: 1)) { context in
                            row(profile, now: context.date)
                        }
                    }
                } footer: {
                    Text("Distances and heights use the last reported points. Battery and position arrive separately. Change GPS source in Tracking.")
                }
            }
            .safeAreaInset(edge: .top, spacing: 0) {
                TimelineView(.periodic(from: .now, by: 1)) { context in
                    receiverHeader(now: context.date)
                }
            }
            .navigationTitle("Status")
            .navigationBarTitleDisplayMode(.inline)
        }
    }

    private func batteryLabel(_ level: UInt32) -> String {
        level > 100 ? "Powered" : "\(level)%"
    }

    private func receiverBattery(now: Date) -> String {
        guard let sample = radio.handheldBattery else { return "Unavailable" }
        let time = sample.received.map { age($0, now: now) } ?? "Cached • age unknown"
        return "\(batteryLabel(sample.level)) • \(time)"
    }

    /// Keep connection and source visible independently of the scrolling profile list.
    private func receiverHeader(now: Date) -> some View {
        VStack(alignment: .leading, spacing: 5) {
            HStack {
                Label(radio.receiverName ?? "Handheld receiver", systemImage: "antenna.radiowaves.left.and.right")
                    .font(.headline).lineLimit(1)
                Spacer()
                if let id = radio.localID { Text(TrackerProfile.label(id)).font(.caption.monospaced()) }
            }
            Text(radio.status).foregroundColor(radio.connected ? .green : .secondary)
            if radio.connected {
                LabeledContent("Last battery", value: receiverBattery(now: now))
                if let timing = radio.handheldBattery?.timing {
                    Text(timing.details(at: now, label: "Battery sample")).foregroundColor(.secondary)
                }
                if let timestamp = radio.handheld?.timestamp {
                    LabeledContent("Last GPS fix", value: timestamp.formatted(date: .abbreviated, time: .standard))
                } else {
                    LabeledContent("Last GPS fix", value: radio.handheld == nil ? "Unavailable" : "Time unknown")
                }
                if radio.handheld != nil, let warning = ReportTiming.originWarning(radio.handheld?.timestamp, at: now) {
                    Text(warning).foregroundColor(.orange)
                }
                if reference.usePhone, let phone = reference.point, let receiver = radio.handheld?.point {
                    let distance = PositionReference.distance(phone.coordinate, receiver.coordinate)
                    Text("From iPhone • \(distance) • Height \(PositionReference.height(receiver, from: phone))")
                }
            }
            Divider()
            LabeledContent("Reference", value: reference.name).fontWeight(.semibold)
            if reference.usePhone { Text(reference.detail).foregroundColor(.secondary) }
        }
        .font(.caption)
        .monospacedDigit()
        .padding(.horizontal)
        .padding(.vertical, 8)
        .background(.regularMaterial)
    }

    private func age(_ date: Date, now: Date) -> String {
        let seconds = max(0, Int(now.timeIntervalSince(date)))
        var parts = [ElapsedAge.label(seconds) + " ago"]
        // A fresh Bluetooth session cannot make an older saved sample current.
        if radio.sessionStart.map({ date < $0 }) ?? true {
            parts.append("Saved")
        }
        return parts.joined(separator: " • ")
    }

    static func visibilityBinding(_ profiles: TrackerProfiles, id: UInt32) -> Binding<Bool> {
        Binding(
            get: { profiles.profile(for: id)?.shownOnMap ?? false },
            set: { profiles.setShownOnMap($0, for: id) }
        )
    }

    private func row(_ profile: TrackerProfile, now: Date) -> some View {
        let live = radio.reading.flatMap { $0.sender == profile.id ? $0 : nil }
        let reading = live ?? profile.last
        return VStack(alignment: .leading, spacing: 7) {
            HStack {
                Image(systemName: profile.kind.symbol).foregroundColor(profile.tint.color)
                Text(profile.name).font(.headline)
                Spacer()
                Text(TrackerProfile.label(profile.id)).font(.caption.monospaced())
            }
            Toggle("Show on Map", isOn: Self.visibilityBinding(profiles, id: profile.id))
            .toggleStyle(.switch)
            .accessibilityLabel("Show \(profile.name) on Map")
            if profile.shownOnMap {
                if let battery = profile.battery {
                    LabeledContent("Last battery", value: batteryLabel(battery.level))
                    Text("Phone RX " + age(battery.received, now: now)).foregroundColor(.secondary)
                    Text(battery.timing?.details(at: now, label: "Sample") ?? "Sample and radio times unknown")
                        .font(.caption).foregroundColor(.secondary)
                } else {
                    LabeledContent("Last battery", value: "Unavailable")
                }
                if let reading {
                    LabeledContent("Last position", value: reading.received.formatted(date: .abbreviated, time: .standard))
                    Text("Phone RX " + age(reading.received, now: now)).foregroundColor(.secondary)
                    Text(reading.timing?.details(at: now, label: "GPS fix") ?? "GPS and radio times unknown")
                        .font(.caption).foregroundColor(.secondary)
                    if let warning = reading.warning(at: now) {
                        Text(warning).foregroundColor(.orange)
                    }
                } else {
                    LabeledContent("Last position", value: "Never received")
                }
                if radio.tracker == profile.id && radio.noFix {
                    Text("No fix in latest report").foregroundColor(.orange)
                }
                if let origin = reference.point, let reading {
                    LabeledContent("Distance", value: PositionReference.distance(origin.coordinate, reading.point.coordinate))
                } else {
                    LabeledContent("Distance", value: "Unavailable")
                }
                LabeledContent("Height difference", value: PositionReference.height(reading?.point, from: reference.point))
            }
        }
        .font(.subheadline)
        .monospacedDigit()
        .padding(.vertical, 4)
    }
}
