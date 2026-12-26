package com.dcotz.dogtracking

import android.app.AlertDialog
import android.view.*
import android.widget.*
import java.time.Instant

fun MainActivity.messages(channel: Channel?): View {
    if (channel == null)
        return page {
            addView(
                row().apply {
                    flex(button("Fetch Messages", app.usable) { app.checkMessages() })
                    addView(
                        button("🗑") {
                                ask(
                                    "Clear all history?",
                                    "Erase messages on this phone for every receiver. Other copies remain.",
                                    "Clear",
                                ) {
                                    db.chats.clear()
                                    db.save()
                                    app.alerts.clearAll()
                                }
                            }
                            .apply { contentDescription = "Clear all message history" }
                    )
                }
            )
            section("${db.receiver} • ${app.status}")
            if (app.fetchStatus.isNotEmpty()) addView(label(app.fetchStatus))
            if (app.channels.isEmpty())
                addView(label("Connect a handheld in Tracking to load channels."))
            for (c in app.channels.values) {
                val lines = db.history(c.key)
                val count = lines.count { it.unread }
                addView(
                    button(
                            "${c.slot} · ${c.name} • $count unread\n" +
                                (lines.lastOrNull()?.body?.take(85) ?: "No messages")
                        ) {
                            show(4, c)
                        }
                        .apply { gravity = Gravity.START }
                )
            }
        }
    val token = app.session
    val root = column()
    root.addView(button("‹  ${channel.slot} · ${channel.name}") { show(4) })
    val list = column()
    val scroll = ScrollView(this).apply { addView(list) }
    root.fill(scroll)
    val input =
        EditText(this).apply {
            hint = "Group message"
            maxLines = 4
            isSaveEnabled = false
        }
    val info = label("", 13)
    val send =
        button("↑") {
                if (token == app.session && app.usable) {
                    app.send(channel, input.text.toString())
                    input.setText("")
                }
            }
            .apply { contentDescription = "Send message" }
    val share =
        button("➤") {
                AlertDialog.Builder(this)
                    .setItems(arrayOf("Share my position", "Request assistance")) { _, i ->
                        if (app.session == token) preview(channel, i == 1)
                    }
                    .show()
            }
            .apply { contentDescription = "Share position" }
    root.addView(info)
    root.addView(
        row().apply {
            addView(share, dp(52), -2)
            flex(input)
            addView(send, dp(52), -2)
        }
    )
    fun controls() {
        val bytes = input.text.toString().toByteArray().size
        val enabled = app.usable && app.session == token && app.channels[channel.slot] == channel
        info.text =
            "$bytes / 200 UTF-8 bytes • " +
                when {
                    !app.ready -> "Offline • read only"
                    app.session != token -> "Session changed"
                    !enabled -> "Busy"
                    else -> "Group broadcast"
                }
        input.isEnabled = enabled
        send.isEnabled = enabled && bytes <= 200 && input.text.isNotBlank()
        share.isEnabled = enabled
    }
    input.watch(::controls)
    var last = ""
    render = {
        if (token != app.session || app.channels[channel.slot] != channel) {
            input.setText("")
            show(4)
        } else {
            controls()
            val lines = db.history(channel.key)
            if (app.foreground && lines.any { it.unread }) {
                lines.forEach { it.unread = false }
                db.save()
                app.alerts.clear(channel.key)
            }
            val hash = lines.toString() + app.names.hashCode()
            if (hash != last) {
                last = hash
                list.removeAllViews()
                for (line in lines) {
                    val mine = line.sender == 0L
                    val from = if (mine) "You" else app.name(line.sender)
                    val bubble = label("$from\n${line.body}\n${date(line.at)} • ${line.state}", 15)
                    bubble.setTextIsSelectable(true)
                    bubble.setBackgroundColor(if (mine) 0xffcef4e4.toInt() else 0xffe9eff6.toInt())
                    list.addView(
                        bubble,
                        LinearLayout.LayoutParams(-2, -2).apply {
                            gravity = if (mine) Gravity.END else Gravity.START
                            setMargins(dp(10), dp(6), dp(10), dp(6))
                        },
                    )
                }
                scroll.post { scroll.fullScroll(View.FOCUS_DOWN) }
            }
        }
    }
    return root
}

private fun MainActivity.preview(channel: Channel, help: Boolean) {
    val token = app.session
    val phone = app.phone
    val fix = app.origin
    val body =
        if (fix == null) ""
        else
            (if (help) "I need assistance. Please reply. " else "My position: ") +
                fix.coords() +
                " https://maps.google.com/?q=" +
                fix.coords()
    val dialog =
        AlertDialog.Builder(this)
            .setTitle("${channel.slot} · ${channel.name} · ${app.source}")
            .setMessage("")
            .setNegativeButton("Cancel", null)
            .setNeutralButton("Refresh position", null)
            .setPositiveButton("Broadcast", null)
            .show()
    fun valid() =
        token == app.session && app.channels[channel.slot] == channel && phone == app.phone
    fun update() {
        val wait = 11 - (now() - app.guardTime)
        val report =
            if (fix?.fresh() != true) "Fresh timestamped position required. Refresh position."
            else
                "$body\n\n${Instant.ofEpochSecond(fix.time.source!!)} • ${age(fix.time.source)}" +
                    (fix.accuracy?.let { " ±$it m" } ?: "")
        dialog.setMessage(
            report +
                "\n\nBroadcast precise coordinates as text and a native position to this group. The radio may redirect or suppress the position. This does not contact emergency services." +
                if (wait > 0) "\nWait $wait seconds." else ""
        )
        dialog.getButton(-1).isEnabled = valid() && app.usable && fix?.fresh() == true && wait <= 0
    }
    dialog.getButton(-1).setOnClickListener {
        if (valid() && app.usable && fix?.fresh() == true && now() - app.guardTime >= 11) {
            app.send(channel, body, fix)
            dialog.dismiss()
        } else update()
    }
    dialog.getButton(-3).setOnClickListener {
        dialog.dismiss()
        if (valid()) window.decorView.post { preview(channel, help) }
    }
    dialog.setOnDismissListener {
        if (refreshDialog != null && !dialog.isShowing) refreshDialog = null
    }
    refreshDialog = ::update
    update()
}
