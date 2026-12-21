import Foundation
import CryptoKit

/// A valid horizontal position in decimal degrees. Optional heights preserve older saved fixes.
struct TrackerPosition: Codable {
    let latitude: Double
    let longitude: Double
    var msl: Double?
    var ellipsoid: Double?
}

/// Meshtastic BLE frames. Keep channel labels and routing metadata, never keys.
enum MeshProtocol {
    enum Event {
        case channel(UInt32, String?, String)
        case hopLimit(UInt32)
        case text(UInt32, UInt32, UInt32, String, UInt32?)
        case identity(UInt32)
        case shortName(UInt32, String)
        case handheld(TrackerPosition?, Date?, cachedBattery: UInt32?, name: String?)
        case handheldInfo(name: String?, battery: UInt32?)
        case battery(UInt32, UInt32)
        case complete(UInt32)
        case directoryNode(UInt32, String?)
        case position(UInt32, TrackerPosition?)
        case reboot
    }

    /// PhoneAPI reserves two want_config_id values. Full setup uses a normal
    /// nonce. Each reply must echo the request that is currently outstanding.
    enum SyncRequest: UInt32 {
        case fast = 69420
        case nodes = 69421
        case full = 69422

        var data: Data {
            var bytes = Data([0x18]) // ToRadio.want_config_id, field 3
            var value = rawValue
            while value >= 128 {
                bytes.append(UInt8(value & 127) | 128)
                value >>= 7
            }
            bytes.append(UInt8(value))
            return bytes
        }
    }

    private static func nameEvent(_ number: UInt32, user: Fields?) -> Event? {
        guard number != 0, number != UInt32.max, let name = shortName(user) else { return nil }
        return .shortName(number, name)
    }

    private static func shortName(_ user: Fields?) -> String? {
        guard let bytes = user?.bytes[3],
              let raw = String(data: bytes, encoding: .utf8) else { return nil }
        let name = raw.components(separatedBy: .controlCharacters).joined()
            .trimmingCharacters(in: .whitespacesAndNewlines)
        return name.isEmpty ? nil : String(name.prefix(16))
    }

    /// Accept a single FromRadio datagram. Unsupported or malformed input yields nil.
    static func decode(_ data: Data, localID: UInt32?, directoryOnly: Bool = false) -> Event? {
        guard let frame = Fields(data) else { return nil }
        if let channel = frame.message(10) {
            // Proto3 omits a zero index. Disabled slots have role zero.
            let index = channel.integer(1) ?? 0
            guard index < 8 else { return nil }
            guard let role = channel.integer(3), role == 1 || role == 2 else {
                return .channel(index, nil, "")
            }
            let name = shortName(channel.message(2)) ?? (role == 1 ? "Primary" : "Secondary")
            // A reused slot or name must not expose the prior group's messages.
            // Retain only a fingerprint. Never archive the channel settings or PSK.
            guard let raw = frame.bytes[10] else { return nil }
            let fingerprint = SHA256.hash(data: raw).map { String(format: "%02x", $0) }.joined()
            return .channel(index, name, fingerprint)
        }
        if let hops = frame.message(5)?.message(6)?.integer(8), (1...7).contains(hops) {
            return .hopLimit(hops)
        }
        if let info = frame.message(3), let number = info.integer(1) {
            return .identity(number)
        }
        // Only the handheld may supply a cached location. Never replay a dog's NodeInfo.
        if let node = frame.message(4), let number = node.integer(1) {
            if directoryOnly {
                guard number != 0, number != UInt32.max else { return nil }
                return .directoryNode(number, shortName(node.message(2)))
            }
            if number == localID {
                // NodeInfo.device_metrics has no battery sample time.
                let name = shortName(node.message(2))
                let level = node.message(6)?.integer(1)
                if let position = node.message(3) {
                    return handheldEvent(position, cachedBattery: level, name: name)
                }
                guard name != nil || level != nil else { return nil }
                return .handheldInfo(name: name, battery: level)
            }
            return nameEvent(number, user: node.message(2))
        }
        if let id = frame.integer(7), id != 0 { return .complete(id) }
        if frame.integer(8) == 1 { return .reboot }
        guard let packet = frame.message(2),
              let sender = packet.fixed[1], sender != 0, sender != UInt32.max,
              packet.integer(14) != 1, packet.integer(21) != 5,
              packet.bytes[5] == nil, let decoded = packet.message(4) else { return nil }
        // Never put direct or PKI messages into a group conversation.
        if decoded.integer(1) == 1 {
            guard packet.fixed[2] == UInt32.max, packet.integer(17) != 1,
                  let bytes = decoded.bytes[2], !bytes.isEmpty, bytes.count <= 233,
                  let body = String(data: bytes, encoding: .utf8) else { return nil }
            return .text(packet.integer(3) ?? 0, sender, packet.fixed[6] ?? 0, body, packet.fixed[7])
        }
        if decoded.integer(1) == 4 { // NODEINFO_APP carries a User message.
            return nameEvent(sender, user: decoded.message(2))
        }
        if decoded.integer(1) == 67,
           let level = decoded.message(2)?.message(2)?.integer(1) {
            // TELEMETRY_APP → device_metrics → optional battery_level. Zero is present.
            return .battery(sender, level)
        }
        guard decoded.integer(1) == 3 else { return nil } // POSITION_APP

        let position = decoded.message(2)
        if sender == localID { return handheldEvent(position) }
        return .position(sender, coordinates(position))
    }

    // Leave room for packet overhead on transmit. Accept the full 233 bytes on receive.
    static let textLimit = 200

    /// Encode ToRadio.packet with a broadcast destination. The handheld supplies
    /// the sender, packet ID and channel encryption. Lengths count UTF-8 bytes.
    static func broadcast(_ text: String, channel: UInt32, hops: UInt32) -> Data? {
        guard channel < 8, (1...7).contains(hops), !text.isEmpty,
              text.utf8.count <= textLimit else { return nil }

        return broadcast(Data(text.utf8), port: 1, channel: channel, hops: hops)
    }

    /// POSITION_APP uses signed ten-millionths of a degree and a UTC fix timestamp.
    static func position(_ fix: SharedFix, channel: UInt32, hops: UInt32) -> Data {
        func fixed(_ tag: UInt8, _ value: UInt32) -> Data {
            var little = value.littleEndian
            return Data([tag]) + withUnsafeBytes(of: &little) { Data($0) }
        }
        var body = fixed(0x0d, UInt32(bitPattern: fix.latitude))
        body.append(fixed(0x15, UInt32(bitPattern: fix.longitude)))
        let seconds = UInt32(fix.timestamp.timeIntervalSince1970)
        body.append(fixed(0x25, seconds))
        body.append(contentsOf: [0x28, 3]) // LOC_EXTERNAL
        body.append(fixed(0x3d, seconds))
        body.append(contentsOf: [0xb8, 0x01, 32]) // precision_bits, field 23
        return broadcast(body, port: 3, channel: channel, hops: hops)
    }

    private static func broadcast(_ payload: Data, port: UInt8, channel: UInt32, hops: UInt32) -> Data {
        // All three nested lengths are below 16 KiB, so need at most two bytes.
        func field(_ tag: UInt8, _ body: Data) -> Data {
            let count = body.count
            let length: [UInt8] = count < 128 ? [UInt8(count)]
                : [UInt8(count & 127) | 128, UInt8(count >> 7)]
            return Data([tag] + length) + body
        }
        let decoded = Data([0x08, port]) + field(0x12, payload)
        var packet = Data([0x15, 255, 255, 255, 255, 0x18, UInt8(channel)])
        packet.append(field(0x22, decoded))
        packet.append(contentsOf: [0x48, UInt8(hops)])
        return field(0x0a, packet)
    }

    private static func handheldEvent(_ position: Fields?, cachedBattery: UInt32? = nil, name: String? = nil) -> Event {
        // Field 7 is the GPS timestamp. Device clock time alone cannot date a fix.
        let seconds = position?.fixed[7] ?? 0
        let date = seconds == 0 ? nil : Date(timeIntervalSince1970: Double(seconds))
        return .handheld(coordinates(position), date, cachedBattery: cachedBattery, name: name)
    }

    private static func coordinates(_ position: Fields?) -> TrackerPosition? {
        guard let position,
              let lat = position.fixed[1], let lon = position.fixed[2],
              lat != 0 || lon != 0, position.integer(18) != 1 else {
            return nil
        }
        // sfixed32 is signed and little endian. Zero on either axis alone is valid.
        let latitude = Double(Int32(bitPattern: lat)) / 10_000_000
        let longitude = Double(Int32(bitPattern: lon)) / 10_000_000
        guard abs(latitude) <= 90, abs(longitude) <= 180 else {
            return nil
        }
        var point = TrackerPosition(latitude: latitude, longitude: longitude)
        // A reported 2D fix cannot supply a reliable height. Missing fix type is common.
        if position.integer(18) != 2 {
            point.msl = position.signedInt32(3).map { Double($0) }
            if let raw = position.integer(9) {
                // altitude_hae is sint32 (zigzag), unlike the signed MSL varint.
                let magnitude = Double(raw >> 1)
                point.ellipsoid = (raw & 1) == 0 ? magnitude : -magnitude - 1
            }
        }
        return point
    }
}

/// Bounded proto3 reader for BLE datagrams. Descend only through requested fields,
/// never recursively interpret arbitrary length-delimited values as messages.
private struct Fields {
    private var numbers: [Int: UInt64] = [:]
    private(set) var fixed: [Int: UInt32] = [:]
    private(set) var bytes: [Int: Data] = [:]

    func integer(_ field: Int) -> UInt32? {
        guard let value = numbers[field] else { return nil }
        return UInt32(exactly: value)
    }

    func signedInt32(_ field: Int) -> Int32? {
        guard let raw = numbers[field] else { return nil }
        // Negative protobuf int32 values are sign-extended to ten-byte varints.
        return Int32(exactly: Int64(bitPattern: raw))
    }

    func message(_ field: Int) -> Fields? {
        guard let value = bytes[field] else { return nil }
        return Fields(value)
    }

    init?(_ data: Data) {
        var input = ArraySlice(data)
        func varint() -> UInt64? {
            var value: UInt64 = 0
            for shift in stride(from: 0, through: 63, by: 7) {
                guard let byte = input.popFirst(), shift < 63 || byte <= 1 else { return nil }
                value |= UInt64(byte & 0x7f) << shift
                if byte < 128 { return value }
            }
            return nil
        }
        while !input.isEmpty {
            guard let tag = varint(), tag >= 8, tag <= UInt64(UInt32.max) else { return nil }
            let field = Int(tag >> 3)
            switch tag & 7 {
            case 0:
                guard let value = varint() else { return nil }
                numbers[field] = value
            case 1:
                guard input.count >= 8 else { return nil }
                input = input.dropFirst(8)
            case 2:
                guard let size = varint(), size <= UInt64(input.count) else { return nil }
                bytes[field] = Data(input.prefix(Int(size)))
                input = input.dropFirst(Int(size))
            case 5:
                guard input.count >= 4 else { return nil }
                fixed[field] = input.prefix(4).reversed().reduce(UInt32(0)) { ($0 << 8) | UInt32($1) }
                input = input.dropFirst(4)
            default:
                return nil
            }
        }
    }
}
