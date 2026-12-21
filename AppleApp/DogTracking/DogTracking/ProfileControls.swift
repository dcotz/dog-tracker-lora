import SwiftUI
import UIKit

extension TrackerProfile.Tint {
    /// Native picker menus can replace a template symbol's tint with system grey.
    /// Draw the same colour as the profile icon into an original-rendering image.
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

extension TrackerProfile.Kind {
    var sectionName: String {
        switch self {
        case .dog: return "My dogs"
        case .person: return "People"
        case .station: return "Base stations"
        }
    }

    var noun: String {
        switch self {
        case .dog: return "dog"
        case .person: return "person"
        case .station: return "base station"
        }
    }

    var symbol: String {
        switch self {
        case .dog: return "pawprint.fill"
        case .person: return "figure.walk"
        case .station: return "antenna.radiowaves.left.and.right"
        }
    }
}

/// A separate draft keeps Cancel from changing a saved profile.
private struct Draft: Identifiable {
    let id = UUID()
    let kind: TrackerProfile.Kind
    let original: UInt32?
    var name: String
    var node: String
    var tint: TrackerProfile.Tint

    init(kind: TrackerProfile.Kind, profile: TrackerProfile? = nil) {
        self.kind = kind
        original = profile?.id
        name = profile?.name ?? ""
        node = profile.map { TrackerProfile.label($0.id) } ?? ""
        tint = profile?.tint ?? .blue
    }
}

private extension MeshReceiver {
    func senderLabel(_ id: UInt32) -> String {
        let name = shortName(for: id) ?? "Unknown"
        return "\(name) - \(TrackerProfile.label(id))"
    }
}

/// Choosing a sender only fills the draft ID.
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
    @State private var draft: Draft?

    var body: some View {
        ForEach(TrackerProfile.Kind.allCases, id: \.self) { kind in
            profileSection(kind)
        }
        .sheet(item: $draft) { item in
            ProfileEditor(draft: item, radio: radio, profiles: profiles)
        }
    }

    private func profileSection(_ kind: TrackerProfile.Kind) -> some View {
        Section(kind.sectionName) {
            if kind == .dog, let warning = profiles.warning { Text(warning).foregroundColor(.red) }
            ForEach(profiles.items.filter { $0.kind == kind }) { entry in
                HStack {
                    Button {
                        radio.select(entry.id)
                    } label: {
                        HStack {
                            Image(systemName: kind.symbol).foregroundColor(entry.tint.color)
                            VStack(alignment: .leading) {
                                Text(entry.name).foregroundColor(.primary)
                                Text(TrackerProfile.label(entry.id)).font(.caption.monospaced())
                            }
                            Spacer()
                            if radio.tracker == entry.id { Image(systemName: "checkmark") }
                        }.contentShape(Rectangle())
                    }
                    .disabled(entry.id == radio.localID)
                    Button("Edit") { draft = Draft(kind: kind, profile: entry) }
                }
                .buttonStyle(.borderless)
            }
            Button {
                draft = Draft(kind: kind)
            } label: {
                Label("Add \(kind.noun)", systemImage: "plus.circle")
            }
        }
    }
}

private struct ProfileEditor: View {
    @Environment(\.dismiss) private var dismiss
    @State private var draft: Draft
    @ObservedObject var radio: MeshReceiver
    @ObservedObject var profiles: TrackerProfiles
    @State private var confirmDelete = false

    init(draft: Draft, radio: MeshReceiver, profiles: TrackerProfiles) {
        _draft = State(initialValue: draft)
        self.radio = radio
        self.profiles = profiles
    }

    private var name: String { draft.name.trimmingCharacters(in: .whitespacesAndNewlines) }
    private var node: UInt32? { TrackerProfile.parse(draft.node) }

    private var issue: String? {
        guard let node else { return "Enter eight hexadecimal digits, optionally prefixed by !." }
        if node == radio.localID { return "Choose a node other than the connected handheld." }
        if node != draft.original && profiles.profile(for: node) != nil {
            return "This node ID already belongs to a saved profile."
        }
        return nil
    }

    var body: some View {
        NavigationStack {
            Form {
                Section("\(draft.kind.noun.capitalized) name") {
                    TextField("Name", text: $draft.name)
                    if draft.kind == .station {
                        Text("The station appears on Map after it reports a position. Adding it here does not change mesh routing.")
                            .font(.caption).foregroundColor(.secondary)
                    } else if draft.kind == .person {
                        Text("Ask before saving someone’s shared location.")
                            .font(.caption).foregroundColor(.secondary)
                    }
                }
                Section("Meshtastic node ID") {
                    if draft.original == nil {
                        PositionSenderMenu(radio: radio) { id in
                            // Keep the active tracker and local name intact until Save.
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
                        .confirmationDialog("Delete this profile and its saved position?", isPresented: $confirmDelete,
                                            titleVisibility: .visible) {
                            Button("Delete", role: .destructive) {
                                if profiles.remove(original) {
                                    if radio.tracker == original { radio.clearSelection() }
                                    dismiss()
                                }
                            }
                        }
                }
            }
            .navigationTitle(draft.original == nil ? "Add \(draft.kind.noun)" : "Edit \(draft.kind.noun)")
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Save") {
                        guard let node else { return }
                        let profile = TrackerProfile(id: node, name: name, tint: draft.tint, category: draft.kind)
                        if profiles.save(profile, replacing: draft.original, live: radio.reading) {
                            radio.select(node)
                            dismiss()
                        }
                    }.disabled(name.isEmpty || issue != nil)
                }
            }
        }
    }
}
