import SwiftUI
import UIKit

extension TrackerProfile.Tint {
    /// Native picker menus can replace a template symbol's tint with system grey.
    /// Draw the same colour as the profile paw into an original-rendering image.
    var swatch: Image {
        let renderer = UIGraphicsImageRenderer(size: CGSize(width: 20, height: 20))
        let image = renderer.image { context in
            context.cgContext.setFillColor(UIColor(color).cgColor)
            context.cgContext.fillEllipse(in: CGRect(x: 2, y: 2, width: 16, height: 16))
        }
        return Image(uiImage: image.withRenderingMode(.alwaysOriginal)).renderingMode(.original)
    }

    var color: Color {
        switch self {
        case .blue: return .blue
        case .teal: return .teal
        case .green: return .green
        case .orange: return .orange
        case .pink: return .pink
        case .purple: return .purple
        case .red: return .red
        }
    }
}

/// A separate draft keeps Cancel from changing a saved profile.
private struct Draft: Identifiable {
    let id = UUID()
    let original: UInt32?
    var name: String
    var node: String
    var tint: TrackerProfile.Tint

    init(profile: TrackerProfile? = nil, suggested: UInt32? = nil) {
        original = profile?.id
        name = profile?.name ?? ""
        node = (profile?.id ?? suggested).map(TrackerProfile.label) ?? ""
        tint = profile?.tint ?? .blue
    }
}

private extension MeshReceiver {
    func senderLabel(_ id: UInt32) -> String {
        let name = shortName(for: id) ?? "Unknown"
        return "\(name) - \(TrackerProfile.label(id))"
    }
}

/// Both pickers use the same live list. The caller decides when to switch trackers.
private struct PositionSenderMenu: View {
    @ObservedObject var radio: MeshReceiver
    let choose: (UInt32) -> Void

    var body: some View {
        Menu("Choose a position sender") {
            ForEach(radio.senders, id: \.self) { id in
                Button(radio.senderLabel(id)) { choose(id) }
            }
        }
        .disabled(radio.senders.isEmpty)
    }
}

struct ProfileControls: View {
    @ObservedObject var radio: MeshReceiver
    @ObservedObject var profiles: TrackerProfiles
    @State private var entry = ""
    @State private var draft: Draft?

    private var candidate: UInt32? {
        guard let id = TrackerProfile.parse(entry), id != radio.localID else { return nil }
        return id
    }

    private func select(_ id: UInt32) {
        radio.select(id)
        entry = ""
    }

    var body: some View {
        Section("My dogs") {
            if let warning = profiles.warning { Text(warning).foregroundColor(.red) }
            ForEach(profiles.dogs) { dog in
                HStack {
                    Button {
                        select(dog.id)
                    } label: {
                        HStack {
                            Image(systemName: "pawprint.fill").foregroundColor(dog.tint.color)
                            VStack(alignment: .leading) {
                                Text(dog.name).foregroundColor(.primary)
                                Text(TrackerProfile.label(dog.id)).font(.caption.monospaced())
                            }
                            Spacer()
                            if radio.tracker == dog.id { Image(systemName: "checkmark") }
                        }.contentShape(Rectangle())
                    }
                    .disabled(dog.id == radio.localID)
                    Button("Edit") { draft = Draft(profile: dog) }
                }
                .buttonStyle(.borderless)
            }
            Button {
                let current = candidate ?? radio.tracker
                draft = Draft(suggested: profiles.profile(for: current) == nil ? current : nil)
            } label: {
                Label("Add dog", systemImage: "plus.circle")
            }
        }
        .sheet(item: $draft) { item in
            ProfileEditor(draft: item, radio: radio, profiles: profiles) { entry = "" }
        }

        Section {
            if let selected = radio.tracker {
                LabeledContent("Tracking", value: radio.senderLabel(selected))
            }
            Text("Tracker node ID").font(.caption).foregroundColor(.secondary)
            TextField("!1234abcd", text: $entry)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .keyboardType(.asciiCapable)
            Button("Select tracker") {
                if let id = candidate { select(id) }
            }.disabled(candidate == nil)
            if !radio.senders.isEmpty {
                PositionSenderMenu(radio: radio, choose: select)
            }
        } header: {
            Text("Tracker")
        } footer: {
            Text("Tap a saved dog above or enter eight hexadecimal digits. Only saved dogs keep their last position.")
        }
    }
}

private struct ProfileEditor: View {
    @Environment(\.dismiss) private var dismiss
    @State private var draft: Draft
    @ObservedObject var radio: MeshReceiver
    @ObservedObject var profiles: TrackerProfiles
    let finished: () -> Void
    @State private var confirmDelete = false

    init(draft: Draft, radio: MeshReceiver, profiles: TrackerProfiles, finished: @escaping () -> Void) {
        _draft = State(initialValue: draft)
        self.radio = radio
        self.profiles = profiles
        self.finished = finished
    }

    private var name: String { draft.name.trimmingCharacters(in: .whitespacesAndNewlines) }
    private var node: UInt32? { TrackerProfile.parse(draft.node) }

    private var issue: String? {
        guard let node else { return "Enter eight hexadecimal digits, optionally prefixed by !." }
        if node == radio.localID { return "Choose the tracker, not the handheld receiver." }
        if node != draft.original && profiles.profile(for: node) != nil {
            return "This node ID already belongs to a saved dog."
        }
        return nil
    }

    var body: some View {
        NavigationStack {
            Form {
                Section("Dog name") { TextField("Dog name", text: $draft.name) }
                Section("Meshtastic node ID") {
                    if draft.original == nil {
                        PositionSenderMenu(radio: radio) { id in
                            // Keep the active tracker and local dog name intact until Save.
                            draft.node = TrackerProfile.label(id)
                        }
                        if radio.senders.isEmpty {
                            Text("Connect and wait for a position, or enter the ID below.")
                                .font(.caption)
                                .foregroundColor(.secondary)
                        }
                    }
                    TextField("!1234abcd", text: $draft.node)
                        .autocorrectionDisabled()
                        .textInputAutocapitalization(.never)
                        .keyboardType(.asciiCapable)
                    if let issue {
                        Text(issue).foregroundColor(.secondary)
                    } else if draft.original != nil && node != draft.original {
                        Text("Changing ID removes the previous tracker’s saved position.").foregroundColor(.orange)
                    }
                }
                Picker("Display colour", selection: $draft.tint) {
                    ForEach(TrackerProfile.Tint.allCases, id: \.self) { tint in
                        Label {
                            Text(tint.rawValue.capitalized)
                        } icon: {
                            tint.swatch
                        }
                        .tag(tint)
                    }
                }
                if let warning = profiles.warning { Text(warning).foregroundColor(.red) }
                if let original = draft.original {
                    Button("Delete profile", role: .destructive) { confirmDelete = true }
                        .confirmationDialog("Delete this dog and its saved position?", isPresented: $confirmDelete,
                                            titleVisibility: .visible) {
                            Button("Delete", role: .destructive) {
                                if profiles.remove(original) {
                                    if radio.tracker == original { radio.clearSelection() }
                                    finished()
                                    dismiss()
                                }
                            }
                        }
                }
            }
            .navigationTitle(draft.original == nil ? "Add dog" : "Edit dog")
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Save") {
                        guard let node else { return }
                        let profile = TrackerProfile(id: node, name: name, tint: draft.tint)
                        if profiles.save(profile, replacing: draft.original, live: radio.reading) {
                            radio.select(node)
                            finished()
                            dismiss()
                        }
                    }.disabled(name.isEmpty || issue != nil)
                }
            }
        }
    }
}
