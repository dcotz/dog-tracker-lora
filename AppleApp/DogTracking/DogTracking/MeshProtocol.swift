import Foundation

/// A valid horizontal position in decimal degrees. No phone location is used.
struct TrackerPosition: Codable {
    let latitude: Double
    let longitude: Double
}

/// Read-only subset of meshtastic/mesh.proto. Ignore all config and key material.
enum MeshProtocol {
    enum Event {
        case identity(UInt32)
        case complete
        case position(UInt32, TrackerPosition?)
        case reboot
    }

    // PhoneAPI.h SPECIAL_NONCE_ONLY_CONFIG avoids the post-sync NodeDB replay.
    // ToRadio.want_config_id (field 3, varint 69420). BLE has no stream header.
    static let request = Data([0x18, 0xac, 0x9e, 0x04])

    /// Accept a single FromRadio datagram. Unsupported or malformed input yields nil.
    static func decode(_ data: Data) -> Event? {
        guard let frame = Fields(data) else { return nil }
        if let info = frame.message(3), let number = info.integer(1) {
            return .identity(number)
        }
        if frame.integer(7) == 69420 { return .complete }
        if frame.integer(8) == 1 { return .reboot }
        guard let packet = frame.message(2),
              let sender = packet.fixed[1], sender != 0, sender != UInt32.max,
              packet.integer(14) != 1, packet.integer(21) != 5,
              packet.bytes[5] == nil, let decoded = packet.message(4),
              decoded.integer(1) == 3 else { return nil } // POSITION_APP only

        guard let position = decoded.message(2),
              let lat = position.fixed[1], let lon = position.fixed[2],
              lat != 0 || lon != 0, position.integer(18) != 1 else {
            return .position(sender, nil)
        }
        // sfixed32 is signed and little endian. Zero on either axis alone is valid.
        let latitude = Double(Int32(bitPattern: lat)) / 10_000_000
        let longitude = Double(Int32(bitPattern: lon)) / 10_000_000
        guard abs(latitude) <= 90, abs(longitude) <= 180 else {
            return .position(sender, nil)
        }
        return .position(sender, TrackerPosition(latitude: latitude, longitude: longitude))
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
