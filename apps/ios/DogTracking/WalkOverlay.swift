import MapKit
import UIKit

/// A single, user-selected Web Mercator rectangle. The archive contains public
/// map features, never the map's dog annotations or a trail of user locations.
struct WalkArea: Codable {
    let south: Double
    let west: Double
    let north: Double
    let east: Double
    let saved: Date
    let response: Data

    var bounds: MKMapRect {
        let a = MKMapPoint(CLLocationCoordinate2D(latitude: north, longitude: west))
        let b = MKMapPoint(CLLocationCoordinate2D(latitude: south, longitude: east))
        return MKMapRect(x: a.x, y: a.y, width: b.x - a.x, height: b.y - a.y)
    }

    static func dimensions(_ rect: MKMapRect) -> (width: Double, height: Double) {
        let metres = MKMetersPerMapPointAtLatitude(MKMapPoint(x: rect.midX, y: rect.midY).coordinate.latitude)
        return (rect.width * metres / 1000, rect.height * metres / 1000)
    }

    enum Failure: String, LocalizedError {
        case extent = "Zoom in to an area at most 8 km across each way, away from the date line."
        case service = "Map service unavailable. Try again later."
        case incomplete = "No complete road or trail data received. Try a smaller or different area."
        case large = "Too much detail for one download. Zoom in and try again."
        var errorDescription: String? { rawValue }
    }

    static func download(_ rect: MKMapRect) async throws -> WalkArea {
        let size = dimensions(rect)
        guard rect.minX >= 0, rect.minY >= 0, rect.maxX <= MKMapRect.world.maxX,
              rect.maxY <= MKMapRect.world.maxY, size.width > 0, size.height > 0,
              max(size.width, size.height) <= 8 else { throw Failure.extent }
        let nw = MKMapPoint(x: rect.minX, y: rect.minY).coordinate
        let se = MKMapPoint(x: rect.maxX, y: rect.maxY).coordinate
        let box = "\(se.latitude),\(nw.longitude),\(nw.latitude),\(se.longitude)"
        // One explicit, bounded vector query. Never prefetch public raster tiles.
        let query = """
        [out:json][timeout:35][maxsize:67108864];
        (
          way["highway"](\(box));
          way["waterway"](\(box));
          way["natural"="water"](\(box));
          way["railway"="rail"](\(box));
          node["place"~"^(city|town|village|hamlet|locality|suburb)$"](\(box));
          node["natural"="peak"](\(box));
        );
        out body geom(\(box));
        """
        guard let endpoint = URL(string: "https://overpass-api.de/api/interpreter"),
              let encoded = query.addingPercentEncoding(withAllowedCharacters: .alphanumerics) else {
            throw Failure.service
        }
        var request = URLRequest(url: endpoint, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 60)
        request.httpMethod = "POST"
        request.setValue("application/x-www-form-urlencoded", forHTTPHeaderField: "Content-Type")
        request.setValue("DogTracking/0.10 (+https://github.com/dcotz/dog-tracker-lora)", forHTTPHeaderField: "User-Agent")
        request.httpBody = Data("data=\(encoded)".utf8)
        let session = URLSession(configuration: .ephemeral)
        defer { session.invalidateAndCancel() }
        let (data, reply) = try await session.data(for: request)
        guard (reply as? HTTPURLResponse)?.statusCode == 200 else { throw Failure.service }
        guard data.count <= 16_000_000 else { throw Failure.large }
        return WalkArea(south: se.latitude, west: nw.longitude, north: nw.latitude,
                        east: se.longitude, saved: Date(), response: data)
    }
}

/// Immutable geometry is decoded once, away from the main thread. MapKit may
/// request different parts of the overlay concurrently at different zooms.
final class WalkOverlay: NSObject, MKOverlay {
    private struct ResultSet: Decodable {
        let remark: String?
        let elements: [Element]
    }
    private struct Element: Decodable {
        let tags: [String: String]?
        let lat, lon: Double?
        let geometry: [Vertex?]?
    }
    private struct Vertex: Decodable {
        let lat, lon: Double
        var point: MKMapPoint { MKMapPoint(CLLocationCoordinate2D(latitude: lat, longitude: lon)) }
    }
    enum Kind: Int { case water, rail, trail, road, major }
    struct Feature {
        let kind: Kind
        let segments: [MKMapPoint]
        let extent: MKMapRect
    }

    let area: WalkArea
    let features: [Feature]
    let labels: [(MKMapPoint, String)]
    var coordinate: CLLocationCoordinate2D {
        MKMapPoint(x: area.bounds.midX, y: area.bounds.midY).coordinate
    }
    // Outside the download draw a neutral background instead of falling back online.
    var boundingMapRect: MKMapRect { .world }
    func canReplaceMapContent() -> Bool { true }

    init(area: WalkArea) throws {
        let result = try JSONDecoder().decode(ResultSet.self, from: area.response)
        guard result.remark == nil else { throw WalkArea.Failure.incomplete }
        var paths = [Feature]()
        var names = [(MKMapPoint, String)]()
        for item in result.elements {
            guard let tags = item.tags else { continue }
            if let lat = item.lat, let lon = item.lon, let name = tags["name"] {
                names.append((Vertex(lat: lat, lon: lon).point, String(name.prefix(36))))
            }
            guard let geometry = item.geometry else { continue }
            let kind: Kind
            switch tags["highway"] {
            case "motorway", "trunk", "primary", "secondary", "tertiary": kind = .major
            case "path", "track", "footway", "bridleway", "steps", "cycleway": kind = .trail
            case nil: kind = tags["railway"] == nil ? .water : .rail
            default: kind = .road
            }
            // Overpass inserts nulls between clipped portions of a long way.
            for run in geometry.split(whereSeparator: { $0 == nil }) where run.count >= 2 {
                let points = run.compactMap { $0?.point }
                let extent = points.reduce(MKMapRect.null) { box, point in
                    box.union(MKMapRect(x: point.x, y: point.y, width: 1, height: 1))
                }
                paths.append(Feature(kind: kind, segments: points, extent: extent))
            }
        }
        guard paths.contains(where: { $0.kind.rawValue >= Kind.trail.rawValue }) else {
            throw WalkArea.Failure.incomplete
        }
        self.area = area
        features = paths.sorted { $0.kind.rawValue < $1.kind.rawValue }
        labels = names
        super.init()
    }
}

final class WalkRenderer: MKOverlayRenderer {
    override func draw(_ mapRect: MKMapRect, zoomScale: MKZoomScale, in context: CGContext) {
        guard let map = overlay as? WalkOverlay, zoomScale > 0 else { return }
        context.saveGState()
        defer { context.restoreGState() }
        context.setFillColor(UIColor(white: 0.79, alpha: 1).cgColor)
        context.fill(rect(for: mapRect))
        guard map.area.bounds.intersects(mapRect) else { return }
        let coverage = rect(for: map.area.bounds)
        context.clip(to: coverage)
        context.setFillColor(UIColor(red: 0.96, green: 0.96, blue: 0.89, alpha: 1).cgColor)
        context.fill(coverage)
        context.setLineJoin(.round)
        context.setLineCap(.round)
        let unit = 1 / zoomScale
        for way in map.features where way.extent.intersects(mapRect) {
            let style: (UIColor, CGFloat)
            switch way.kind {
            case .major: style = (.systemOrange, 3)
            case .road: style = (.darkGray, 1.6)
            case .trail: style = (UIColor(red: 0.47, green: 0.23, blue: 0.09, alpha: 1), 1.3)
            case .water: style = (.systemBlue, 2)
            case .rail: style = (.gray, 1)
            }
            context.setLineDash(phase: 0, lengths: way.kind == .trail ? [4 * unit, 3 * unit] : [])
            context.setStrokeColor(style.0.cgColor)
            context.setLineWidth(style.1 * unit)
            context.beginPath()
            for (index, vertex) in way.segments.enumerated() {
                let p = point(for: vertex)
                if index == 0 { context.move(to: p) } else { context.addLine(to: p) }
            }
            context.strokePath()
        }
        context.setLineDash(phase: 0, lengths: [])
        context.setStrokeColor(UIColor.systemTeal.cgColor)
        context.stroke(coverage, width: 4 * unit)
        guard coverage.width * zoomScale > 150 else { return }
        UIGraphicsPushContext(context)
        defer { UIGraphicsPopContext() }
        for (location, text) in map.labels {
            let p = point(for: location)
            context.saveGState()
            context.translateBy(x: p.x, y: p.y)
            context.scaleBy(x: unit, y: unit)
            (text as NSString).draw(at: .zero, withAttributes: [
                .font: UIFont.boldSystemFont(ofSize: 12), .foregroundColor: UIColor.black,
                .backgroundColor: UIColor.white.withAlphaComponent(0.82)
            ])
            context.restoreGState()
        }
    }
}
