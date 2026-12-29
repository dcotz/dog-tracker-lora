import Foundation

/// Source is Position.timestamp or Telemetry.time. Neither is the phone receipt
/// date, which remains separate for compatibility with existing saved profiles.
struct ReportTiming: Codable {
    let source: Date?
    let radio: Date?

    // Optional so saved profiles from before build 41 remain readable.
    let report: Date?
    let packetID: UInt32?

    init(source: UInt32?, radio: UInt32?, report: UInt32? = nil,
         packetID: UInt32? = nil, now: Date = Date()) {
        self.report = Self.valid(report, now: now)
        self.packetID = packetID == 0 ? nil : packetID
        self.radio = Self.valid(radio, now: now)
        self.source = Self.valid(source, now: now)
    }

    // Reject unset clocks, pre-Meshtastic dates and excessive forward skew.
    static func valid(_ seconds: UInt32?, now: Date = Date()) -> Date? {
        guard let seconds, seconds >= 1_577_836_800,
              Double(seconds) <= now.timeIntervalSince1970 + 30 else { return nil }
        return Date(timeIntervalSince1970: Double(seconds))
    }

    /// Compare like clocks only. An unchanged fix may arrive in a new report.
    func precedes(_ other: ReportTiming?) -> Bool {
        if let source, let previous = other?.source, source != previous { return source < previous }
        if let radio, let previous = other?.radio { return radio < previous }
        return false
    }

    /// Compare remote positions for one sender. Position.time can order
    /// reports but must never populate the GPS fix age or navigation origin.
    func advancesPosition(over old: ReportTiming?) -> Bool {
        guard let old else { return true }
        if let packetID, packetID == old.packetID { return false }
        if let next = source ?? report, let previous = old.source ?? old.report {
            return next > previous
        }
        guard let previous = old.source ?? old.report ?? old.radio else { return true }
        guard let next = source ?? report ?? radio, next > previous else { return false }
        // An RX-only replacement must also advance the previous radio clock.
        if source == nil && report == nil, let previousRX = old.radio {
            return next > previousRX
        }
        return true
    }

    static let staleAfter: TimeInterval = 90

    static func age(_ date: Date?, at now: Date) -> String {
        guard let date else { return "Unknown" }
        return ElapsedAge.label(max(0, Int(now.timeIntervalSince(date)))) + " ago"
    }

    static func originWarning(_ date: Date?, at now: Date) -> String? {
        guard let date else { return "Receiver fix time unknown" }
        return now.timeIntervalSince(date) >= staleAfter ? "Stale receiver fix" : nil
    }

    func details(at now: Date, label: String) -> String {
        "\(label) \(Self.age(source, at: now)) • Radio RX \(Self.age(radio, at: now))"
    }
}

extension MeshReceiver.Reading {
    /// A recent import must never hide a known old sample or a delayed radio packet.
    func warning(at now: Date) -> String? {
        if let fix = timing?.source, now.timeIntervalSince(fix) >= ReportTiming.staleAfter {
            return "Stale GPS fix"
        }
        if let rx = timing?.radio, now.timeIntervalSince(rx) >= ReportTiming.staleAfter {
            return "Stale radio report"
        }
        if now.timeIntervalSince(received) >= ReportTiming.staleAfter { return "Stale report" }
        return timing?.source == nil ? "Fix time unknown" : nil
    }
}

/// Computed on display, even if the GPS callback stream has gone silent.
/// A Bluetooth acknowledgement confirms only the write to the handheld.
struct HikingHealth {
    let title: String
    let detail: String
    let degraded: Bool

    init(radio: MeshReceiver, phoneFix: Date?, now: Date) {
        self.init(recovery: radio.recovery, bluetoothReady: radio.bluetoothReady,
                  connected: radio.connected, hikeStart: radio.hikeStart, usePhone: radio.usePhone,
                  phoneFix: phoneFix, lastSupply: radio.lastSuccessfulSupply,
                  receiver: radio.handheld, now: now)
    }

    /// Evaluate a single snapshot without starting a Bluetooth session or waiting on timers.
    init(recovery: HikeRecovery?, bluetoothReady: Bool, connected: Bool, hikeStart: Date?,
         usePhone: Bool, phoneFix: Date?, lastSupply: Date?,
         receiver: (point: TrackerPosition, timestamp: Date?)?, now: Date) {
        if let recovery {
            title = "Hiking • Reconnecting"
            detail = "Link lost \(ReportTiming.age(recovery.since, at: now)) • " +
                (!bluetoothReady ? "Waiting for Bluetooth" :
                    recovery.attempts == 0 ? "Preparing connection" : "Attempt \(recovery.attempts) of 4")
            degraded = true
            return
        }
        guard connected, let start = hikeStart else {
            title = connected ? "Inactive" : "Disconnected"
            detail = ""
            degraded = false
            return
        }
        if usePhone {
            let fixOld = phoneFix.map { abs(now.timeIntervalSince($0)) >= 30 } ?? true
            let write = lastSupply
            let overdue = now.timeIntervalSince(write ?? start) >= ReportTiming.staleAfter
            degraded = fixOld || overdue
            let feed = write == nil ? "waiting for first write" : ReportTiming.age(write, at: now)
            let fix = fixOld ? "No recent iPhone fix" : "iPhone fix " + ReportTiming.age(phoneFix, at: now)
            detail = fix + " • Bluetooth write " + feed + (overdue ? " (overdue)" : "")
        } else {
            let date = receiver?.timestamp
            let warning = ReportTiming.originWarning(date, at: now)
            degraded = warning != nil
            detail = receiver == nil ? "No receiver position" :
                (warning ?? "Receiver fix") + (date == nil ? "" : " • " + ReportTiming.age(date, at: now))
        }
        title = degraded ? "Hiking degraded" : "Hiking active"
    }
}
