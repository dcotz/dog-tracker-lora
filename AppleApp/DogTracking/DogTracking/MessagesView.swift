import SwiftUI

struct MessagesView: View {
    @ObservedObject var radio: MeshReceiver

    var body: some View {
        NavigationStack {
            List {
                Section {
                    Label(radio.connected ? (radio.receiverName ?? "Connected") : radio.status,
                          systemImage: radio.connected ? "antenna.radiowaves.left.and.right" : "antenna.radiowaves.left.and.right.slash")
                    if !radio.connected { Text("Connect a handheld in Tracking to chat.") }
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
                    Text("Channel broadcasts may be public. Ask for a reply to confirm receipt. History clears when you connect again or quit.")
                }
            }
            .navigationTitle("Messages")
            .navigationDestination(for: UUID.self) { id in
                Conversation(radio: radio, id: id)
            }
        }
        .id(radio.chatSession)
    }
}

private struct Conversation: View {
    @ObservedObject var radio: MeshReceiver
    let id: UUID
    @State private var draft = ""
    @State private var issue: String?
    @State private var visible = false
    @Environment(\.scenePhase) private var phase

    var body: some View {
        if let chat = radio.chats.first(where: { $0.id == id }) {
            VStack(spacing: 8) {
                Text(radio.connected ? "Group broadcast • Delivery unconfirmed" : "Disconnected • History only")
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
                    TextField("Message channel #\(chat.slot)", text: $draft, axis: .vertical)
                        .lineLimit(1...4).textFieldStyle(.roundedBorder)
                    Button {
                        issue = radio.sendText(draft, to: id)
                        if issue == nil { draft = "" }
                    } label: {
                        Image(systemName: "arrow.up.circle.fill").font(.title)
                    }
                    .accessibilityLabel("Send to channel")
                    .disabled(!radio.connected || radio.pendingMessage != nil ||
                              draft.utf8.count > MeshProtocol.textLimit ||
                              draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }.padding(.horizontal)
                Text("\(draft.utf8.count) / \(MeshProtocol.textLimit) bytes")
                    .font(.caption).foregroundColor(draft.utf8.count > MeshProtocol.textLimit ? Color.red : Color.secondary)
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
        let sender = TrackerProfile.label(message.sender)
        let name = radio.shortName(for: message.sender)
        return VStack(alignment: .leading, spacing: 4) {
            Text(mine ? "You" : (name.map { "\($0) · \(sender)" } ?? sender))
                .font(.caption.bold())
            Text(verbatim: message.text).textSelection(.enabled)
            HStack {
                Text(message.date, style: .time)
                if let delivery = message.delivery { Text(delivery) }
            }.font(.caption2).foregroundColor(.secondary)
        }
        .padding(10)
        .background(mine ? Color.blue.opacity(0.15) : Color.secondary.opacity(0.12),
                    in: RoundedRectangle(cornerRadius: 14))
        .frame(maxWidth: .infinity, alignment: mine ? .trailing : .leading)
    }
}
