import MapKit
import SwiftUI

/// Own one replaceable local map, separate from profiles and the radio session.
@MainActor
final class OfflineMaps: ObservableObject {
    @Published private(set) var saved: WalkOverlay?
    @Published private(set) var enabled = false
    @Published private(set) var busy = false
    @Published private(set) var message: String?
    weak var map: MKMapView?
    private var restored = false

    var active: WalkOverlay? { enabled ? saved : nil }

    private struct Archive: Codable {
        let area: WalkArea
        let enabled: Bool
    }

    private static func file() throws -> URL {
        var folder = try FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask,
                                                  appropriateFor: nil, create: true)
            .appendingPathComponent("WalkMaps", isDirectory: true)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        var flags = URLResourceValues()
        flags.isExcludedFromBackup = true
        try folder.setResourceValues(flags)
        return folder.appendingPathComponent("area.plist")
    }

    func restore() async {
        guard !restored else { return }
        restored = true
        busy = true
        defer { busy = false }
        do {
            let url = try Self.file()
            guard FileManager.default.fileExists(atPath: url.path) else { return }
            let (layer, useOffline) = try await Task.detached(priority: .userInitiated) {
                let archive = try PropertyListDecoder().decode(Archive.self, from: Data(contentsOf: url))
                return (try WalkOverlay(area: archive.area), archive.enabled)
            }.value
            saved = layer
            enabled = useOffline
            if enabled { showArea() }
        } catch {
            message = "Could not open the saved area. \(error.localizedDescription)"
        }
    }

    func download(_ rect: MKMapRect) async {
        guard !busy else { return }
        busy = true
        message = nil
        defer { busy = false }
        do {
            let area = try await WalkArea.download(rect)
            let layer = try await Task.detached(priority: .userInitiated) {
                try WalkOverlay(area: area)
            }.value
            try await save(layer, enabled: true)
            showArea()
            message = "Area saved. Check the paths before leaving coverage."
        } catch {
            message = "Download failed. \(error.localizedDescription)"
        }
    }

    func select(_ offline: Bool) async {
        guard !busy, let saved else { return }
        busy = true
        defer { busy = false }
        do {
            if enabled != offline { try await save(saved, enabled: offline) }
            message = nil
            if offline { showArea() }
        } catch { message = error.localizedDescription }
    }

    private func save(_ layer: WalkOverlay, enabled: Bool) async throws {
        let url = try Self.file()
        let archive = Archive(area: layer.area, enabled: enabled)
        // Publish only after validation and atomic replacement both succeed.
        try await Task.detached(priority: .userInitiated) {
            let bytes = try PropertyListEncoder().encode(archive)
            try bytes.write(to: url, options: [.atomic, .completeFileProtection])
        }.value
        self.saved = layer
        self.enabled = enabled
    }

    private func showArea() {
        guard let saved else { return }
        map?.setVisibleMapRect(saved.area.bounds, edgePadding: .zero, animated: false)
    }

    func remove() {
        guard !busy else { return }
        do {
            try FileManager.default.removeItem(at: Self.file())
            enabled = false
            saved = nil
            message = nil
        } catch { message = error.localizedDescription }
    }
}

struct OfflineMapSheet: View {
    @ObservedObject var maps: OfflineMaps
    let selection: MKMapRect
    @Environment(\.dismiss) private var dismiss
    @State private var replacing = false
    @State private var deleting = false

    private func download() {
        Task { await maps.download(selection) }
    }

    var body: some View {
        NavigationStack {
            List {
                if maps.busy { ProgressView("Preparing map…") }
                if let message = maps.message { Text(message) }
                if let layer = maps.saved {
                    Section("Saved area") {
                        Text(layer.area.saved.formatted(date: .abbreviated, time: .shortened))
                        Text(ByteCountFormatter.string(fromByteCount: Int64(layer.area.response.count), countStyle: .file))
                        Button(maps.enabled ? "Show saved area" : "Use offline map") {
                            Task {
                                await maps.select(true)
                                if maps.message == nil { dismiss() }
                            }
                        }
                        if maps.enabled {
                            Button("Return to online maps") {
                                Task {
                                    await maps.select(false)
                                    if !maps.enabled { dismiss() }
                                }
                            }
                        }
                        Button("Delete saved area", role: .destructive) { deleting = true }
                            .confirmationDialog("Delete this offline map?", isPresented: $deleting, titleVisibility: .visible) {
                                Button("Delete area", role: .destructive) { maps.remove() }
                            }
                    }
                }
                Section("Visible area") {
                    let size = WalkArea.dimensions(selection)
                    Text(String(format: "%.2f × %.2f km", size.width, size.height))
                    if max(size.width, size.height) > 8 {
                        Text("Close this sheet and zoom in. Each side must be 8 km or less.")
                    } else {
                        Button(maps.saved == nil ? "Download visible area" : "Replace saved area") {
                            if maps.saved == nil { download() } else { replacing = true }
                        }
                        .confirmationDialog("Replace the previous area after download?", isPresented: $replacing,
                                            titleVisibility: .visible) {
                            Button("Download and replace") { download() }
                        }
                    }
                    Text("Pan and zoom before opening this sheet. The download sends the visible bounds to Overpass. Keep the app open until saved.")
                    Text("Offline maps show roads, dashed paths, waterways, railways and place names. Grey marks the area outside your download. Satellite imagery requires an online map.")
                    Link("© OpenStreetMap contributors · ODbL", destination: URL(string: "https://www.openstreetmap.org/copyright")!)
                }
            }
            .disabled(maps.busy)
            .navigationTitle("Offline map")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } } }
        }
    }
}
