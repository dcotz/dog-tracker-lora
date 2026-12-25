import SwiftUI

struct MessagesView: View {
    @ObservedObject var radio: MeshReceiver

    @Binding var path: [UUID]
    @State private var confirmingErase = false

    var body: some View {
        NavigationStack(path: $path) {
            List {
                Section {
                    Label(radio.connected ? (radio.receiverName ?? "Connected") : radio.status,
                          systemImage: radio.connected ? "antenna.radiowaves.left.and.right" : "antenna.radiowaves.left.and.right.slash")
                    if !radio.connected { Text("Connect a handheld in Tracking to chat.") }
                    if let status = radio.fetchStatus {
                        Text(status).font(.subheadline).foregroundColor(.secondary)
                    }
                    if radio.chats.contains(where: { $0.storageIssue }) {
                        Text("History unavailable or unsaved. Unlock the phone, check free space and reconnect.")
                            .foregroundColor(.orange)
                    }
                    if radio.eraseFailed {
                        Text("Could not clear all history. Unlock the phone and try again.").foregroundColor(.orange)
                    }
                }
                Section {
                    if radio.connected && radio.chats.isEmpty {
                        Text("No enabled channels reported. Check your handheld and reconnect.")
                    }
                    ForEach(radio.chats) { chat in
                        NavigationLink(value: chat.id) {
                            VStack(alignment: .leading, spacing: 4) {
                                Text(chat.title).font(.headline)
                                Text(chat.messages.last?.text ?? "No messages yet")
                                    .foregroundColor(.secondary).lineLimit(1)
                            }
                        }
                        .badge(chat.unread)
                    }
                } header: {
                    Text("Channels")
                } footer: {
                    Text("Channel broadcasts may be public. Ask for a reply to confirm receipt. Reconnect to catch up on texts still queued on the handheld. Some messages may be missing. The last 100 per channel are kept on this iPhone.")
                }
            }
            .navigationTitle("Messages")
            .toolbar {
                ToolbarItem(placement: .navigationBarLeading) {
                    Button("Fetch Messages") { radio.fetchMessages() }
                        .disabled(!radio.canFetchMessages)
                }
                ToolbarItem(placement: .navigationBarTrailing) {
                    Button { confirmingErase = true } label: {
                        Label("Clear all history", systemImage: "trash")
                    }
                    .disabled(radio.pendingMessage != nil || radio.fetchID != nil)
                }
            }
            .confirmationDialog("Clear saved chats for all handhelds on this iPhone?",
                                isPresented: $confirmingErase, titleVisibility: .visible) {
                Button("Clear all history", role: .destructive) { radio.clearHistory() }
            }
            .navigationDestination(for: UUID.self) { id in
                Conversation(radio: radio, id: id)
            }
        }
        .id(radio.chatSession)
    }
}

private struct Conversation: View {
    @EnvironmentObject private var profiles: TrackerProfiles
    @ObservedObject var radio: MeshReceiver
    let id: UUID
    @State private var sharing: ShareAction?
    @State private var draft = ""
    @State private var issue: String?
    @State private var visible = false
    @Environment(\.scenePhase) private var phase

    var body: some View {
        if let chat = radio.chats.first(where: { $0.id == id }) {
            VStack(spacing: 8) {
                Text(radio.downloadingNodes ? "Node download • Sending paused" :
                     (radio.connected ? "Group broadcast • Delivery unconfirmed" : "Disconnected • History only"))
                    .font(.caption).foregroundColor(radio.connected ? Color.secondary : Color.orange)
                ScrollViewReader { proxy in
                    ScrollView {
                        LazyVStack(spacing: 12) {
                            if chat.messages.isEmpty { Text("No messages yet").foregroundColor(.secondary) }
                            ForEach(chat.messages) { message in
                                bubble(message).id(message.id)
                            }
                        }.padding(.horizontal)
                    }
                    .onAppear {
                        visible = true
                        if let last = chat.messages.last { proxy.scrollTo(last.id, anchor: .bottom) }
                        markRead()
                    }
                    .onDisappear { visible = false }
                    .onChange(of: chat.messages.last?.id) { last in
                        if let last { proxy.scrollTo(last, anchor: .bottom) }
                        markRead()
                    }
                    .onChange(of: phase) { _ in markRead() }
                }
                Divider()
                if let issue { Text(issue).font(.caption).foregroundColor(.red) }
                HStack {
                    Menu {
                        Button("Share my position") { sharing = .position }
                        Button("Request assistance", role: .destructive) { sharing = .assistance }
                    } label: {
                        Image(systemName: "location.circle").font(.title)
                    }
                    .accessibilityLabel("Position sharing options")
                    .disabled(!radio.connected || radio.gpsBusy || radio.downloadingNodes || radio.pendingMessage != nil)
                    TextField("Message channel #\(chat.slot)", text: $draft, axis: .vertical)
                        .lineLimit(1...4).textFieldStyle(.roundedBorder)
                    Button {
                        issue = radio.sendText(draft, to: id)
                        if issue == nil { draft = "" }
                    } label: {
                        Image(systemName: "arrow.up.circle.fill").font(.title)
                    }
                    .accessibilityLabel("Send to channel")
                    .disabled(!radio.connected || radio.gpsBusy || radio.downloadingNodes || radio.pendingMessage != nil ||
                              draft.utf8.count > MeshProtocol.textLimit ||
                              draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }.padding(.horizontal)
                Text("\(draft.utf8.count) / \(MeshProtocol.textLimit) bytes")
                    .font(.caption).foregroundColor(draft.utf8.count > MeshProtocol.textLimit ? Color.red : Color.secondary)
            }
            .sheet(item: $sharing) { action in
                SharePreview(radio: radio, chat: chat, action: action)
            }
            .navigationTitle(chat.title)
            .navigationBarTitleDisplayMode(.inline)
        } else {
            Text("Channel changed. Go back and choose a channel.")
        }
    }

    private func markRead() {
        if visible && phase == .active { radio.markRead(id) }
    }

    private func bubble(_ message: ChannelChat.Message) -> some View {
        let mine = message.delivery != nil
        let sender = profiles.chatLabel(for: message.sender, shortName: radio.shortName(for: message.sender))
        return VStack(alignment: .leading, spacing: 4) {
            Text(mine ? "You" : sender)
                .font(.caption.bold())
            Text(verbatim: message.text).textSelection(.enabled)
            VStack(alignment: .leading, spacing: 2) {
                Text(message.date.formatted(date: .abbreviated, time: .standard))
                if !mine {
                    Text((message.duringSetup ? "Catch-up • " : "") +
                         (message.radioTime ? "Radio receipt" : "Phone import time"))
                }
                if let delivery = message.delivery { Text(delivery) }
            }.font(.caption2).foregroundColor(.secondary)
        }
        .padding(10)
        .background(mine ? Color.blue.opacity(0.15) : Color.secondary.opacity(0.12),
                    in: RoundedRectangle(cornerRadius: 14))
        .frame(maxWidth: .infinity, alignment: mine ? .trailing : .leading)
    }
}

private enum ShareAction: String, Identifiable {
    case position = "Share my position"
    case assistance = "Request assistance"
    var id: String { rawValue }
}

/// Freeze one sample from the configured source for both confirmed packets.
private struct SharePreview: View {
    @ObservedObject var radio: MeshReceiver
    let chat: ChannelChat
    let action: ShareAction
    @EnvironmentObject private var phone: PhoneLocation
    @State private var preview: SharedFix?
    @State private var issue: String?
    @Environment(\.dismiss) private var dismiss
    @Environment(\.scenePhase) private var phase

    private var assistance: Bool { action == .assistance }

    var body: some View {
        NavigationStack {
            Form {
                Section("Broadcast to") {
                    Text(chat.title).font(.headline)
                    Text("Everyone on this channel may see your precise coordinates in the text, even if position sharing is restricted. Firmware may redirect or block the native position.")
                    Text("This may replace the handheld’s position on other maps. No emergency services are contacted.")
                }
                Section(radio.usePhone ? "iPhone location" : "Receiver location") {
                    if let fix = preview {
                        Text(verbatim: fix.message(assistance: assistance))
                        TimelineView(.periodic(from: .now, by: 1)) { tick in
                            let age = max(0, Int(tick.date.timeIntervalSince(fix.timestamp)))
                            if let accuracy = fix.accuracy { Text("±\(Int(accuracy.rounded(.up))) m") }
                            Text("\(ElapsedAge.label(age)) ago")
                            if !fix.recent {
                                Text("Fix expired. Refresh before sending.").foregroundColor(.orange)
                            }
                        }
                    } else {
                        Text(radio.usePhone ? phone.status : "Waiting for a receiver position with a GPS timestamp.")
                    }
                    Button("Refresh position") {
                        preview = currentFix
                        issue = nil
                    }
                }
                Section {
                    if let issue { Text(issue).foregroundColor(.red) }
                    TimelineView(.periodic(from: .now, by: 1)) { _ in
                        Button(assistance ? "Send assistance request and position" : "Send text and position",
                               role: assistance ? .destructive : nil) {
                            guard let preview else { return }
                            issue = radio.share(preview, assistance: assistance, to: chat.id)
                            if issue == nil { dismiss() }
                        }
                        .disabled(preview?.recent != true || !radio.connected || radio.gpsBusy || radio.downloadingNodes ||
                                  radio.pendingMessage != nil || phase != .active)
                    }
                } footer: {
                    Text("Two separate packets. Neither is guaranteed to arrive. Ask for a reply.")
                }
            }
            .navigationTitle(action.rawValue)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
            }
        }
        .onAppear { preview = currentFix }
        .onChange(of: phase) { state in preview = state == .active ? currentFix : nil }
        .onChange(of: radio.usePhone) { _ in preview = currentFix }
        .onReceive(radio.$handheld) { sample in
            guard phase == .active, !radio.usePhone, preview == nil, let sample else { return }
            preview = SharedFix(receiver: sample.point, timestamp: sample.timestamp)
        }
        .onReceive(phone.$fix) { sample in
            guard phase == .active, radio.usePhone, preview == nil, let sample else { return }
            preview = SharedFix(sample)
        }
    }

    private var currentFix: SharedFix? {
        if radio.usePhone { return phone.fix.flatMap(SharedFix.init) }
        guard let sample = radio.handheld else { return nil }
        return SharedFix(receiver: sample.point, timestamp: sample.timestamp)
    }
}
