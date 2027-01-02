package com.dcotz.dogtracking

import android.Manifest.permission.ACCESS_FINE_LOCATION
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.SystemClock
import android.util.Base64
import org.json.JSONArray
import org.json.JSONObject

/** Explicit ordered ADB requests. Responses stay in memory, never in shared storage. */
class ReceiverBench : BroadcastReceiver() {
    private companion object {
        val added = mutableSetOf<Long>()
        var chatSession = -1
        var priorPackets = emptySet<Long>()
        var station = 0L
        var expectedText = ""
        val timestamp = Regex("""[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}[.][0-9]{3}Z""")
        var scanID = ""
        var started = 0L
        var choices = emptyList<Pair<String, String>>()
        var complete = false
    }

    override fun onReceive(context: Context, intent: Intent) {
        if (!isOrderedBroadcast || intent.action != "com.dcotz.dogtracking.RECEIVER_BENCH") return
        val id = intent.getStringExtra("request") ?: return
        if (!id.matches(Regex("[0-9a-f]{32}"))) return
        val app = context.applicationContext as Tracker
        val out = JSONObject().put("requestID", id)
        try {
            respond(app, intent, id, out)
        } catch (e: IllegalStateException) {
            out.put("error", e.message ?: "Action unavailable")
        } catch (_: SecurityException) {
            out.put("error", "Check Bluetooth and location permissions")
        }
        setResult(1, Base64.encodeToString(out.toString().toByteArray(), Base64.NO_WRAP), null)
    }

    private fun profileRequest(app: Tracker, parts: List<String>, out: JSONObject) {
        val db = app.store
        val types = listOf("dog", "person", "station")
        val ids = 0x1234abcdL..0x1234abcfL
        val action = parts[1]
        if (action != "list") {
            check(parts.size == 6)
            val id = node(parts[2]) ?: error("Invalid node")
            val kind = types.indexOf(parts[3])
            val name = parts[4]
            val color = palette.entries.firstOrNull { it.key.lowercase() == parts[5] }
                ?: error("Invalid color")
            check(id in ids && kind >= 0 && name.isNotBlank())
            val value = Profile(id, name, kind, android.graphics.Color.parseColor(color.value))
            val current = db.profiles.find { it.number == id }
            val result = when (action) {
                "add" -> {
                    check(app.ready && app.ble.open && id != app.local)
                    if (db.profileConflict(id, null)) "duplicate"
                    else {
                        check(db.saveProfile(value, null, select = false))
                        added.add(id)
                        "saved"
                    }
                }
                "remove" -> {
                    if (current == null) "absent"
                    else {
                        check(id in added && current.kind == kind && current.name == name &&
                            current.color == value.color)
                        check(db.deleteProfile(current))
                        added.remove(id)
                        "removed"
                    }
                }
                else -> error("Invalid action")
            }
            out.put("result", result)
        }
        val rows = JSONArray()
        for (p in db.profiles.filter { it.number in ids }) {
            val color = palette.entries.firstOrNull {
                android.graphics.Color.parseColor(it.value) == p.color
            }?.key?.lowercase()
            rows.put("${p.number.toString(16)}/${types[p.kind]}/${p.name}/$color")
        }
        out.put("profiles", rows).put("ids", JSONArray(db.profiles.map { it.number }))
    }

    private fun chatRequest(app: Tracker, action: String, out: JSONObject) {
        val activity = app.currentActivity.get() ?: error("No activity")
        check(app.foreground && activity.tab == 4 && app.ready && app.ble.open)
        val channel = app.channels[1] ?: error("Channel 1 unavailable")
        val lines = app.store.history(channel.key)
        out.put("channel", channel.name).put("local", app.local)
        if (action == "open") {
            activity.show(4, channel)
            chatSession = -1
        }
        check(activity.chat == channel)
        when {
            action == "open" -> return
            action.startsWith("arm/") -> {
                val parts = action.split("/")
                check(parts.size == 3 && timestamp.matches(parts[2]))
                station = node(parts[1]) ?: error("Invalid station")
                expectedText = "Test Message for base station to [Android] [${parts[2]}]"
                out.put("expected", expectedText)
                priorPackets = lines.filter { it.sender == station }.map { it.packet }.toSet()
                chatSession = app.session
            }
            else -> {
                check(chatSession == app.session)
                val incoming = lines.lastOrNull {
                    it.sender == station && it.packet != 0L && it.packet !in priorPackets &&
                        it.body == expectedText
                }
                if (incoming != null) out.put("received", incoming.body)
                if (action.startsWith("reply/")) {
                    val stamp = action.substringAfter("/")
                    check(timestamp.matches(stamp))
                    check(incoming != null && app.usable)
                    chatSession = -1
                    app.send(channel, "Test Message from [Android] to base station [$stamp]")
                    out.put("submitted", true)
                }
            }
        }
    }

    private fun respond(app: Tracker, intent: Intent, id: String, out: JSONObject) {
        val ble = app.ble
        val age = SystemClock.elapsedRealtime() - started
        val op = intent.getStringExtra("op")
        if (op == "status") {
            out.put("status", app.status)
                .put("connected", app.ready && ble.open)
                .put("pending", !app.ready && ble.open)
                .put("hiking", app.hike != null || app.recovery != null)
            if (app.ready && ble.open) {
                out.put("receiverID", app.address).put("receiverName", app.receiverName)
            }
            return
        }
        check(app.hike == null && app.recovery == null) { "Hiking Mode active" }
        if (op?.startsWith("chat/") == true) {
            chatRequest(app, op.substringAfter("/"), out)
            return
        }
        if (op?.startsWith("profiles/") == true) {
            val activity = app.currentActivity.get() ?: error("No activity")
            check(app.foreground && activity.tab == 2)
            profileRequest(app, op.split("/"), out)
            activity.show(2)
            return
        }
        if (op == "nodes" || op == "hide" || op == "show") {
            val activity = app.currentActivity.get() ?: error("No activity")
            check(app.foreground)
            val root = activity.window.decorView
            if (op == "nodes") {
                val map = root.findViewWithTag<FieldMap>("field-map") ?: error("Map unavailable")
                check(activity.tab == 0 && map.isShown)
                out.put("configured", JSONArray(app.store.profiles.map { it.number }))
                    .put("markers", JSONArray(map.drawnNodeIds))
            } else {
                check(activity.tab == 3)
                val node = intent.getStringExtra("node")?.toLongOrNull() ?: error("Missing node")
                val toggle = root.findViewWithTag<android.widget.Switch>("visibility-$node")
                    ?: error("No Status switch")
                val shown = op == "show"
                if (toggle.isChecked != shown) toggle.performClick()
                check(app.store.profiles.any { it.number == node && it.visible == shown })
                out.put("shown", shown)
            }
            return
        }
        if (op == "disconnect") {
            scanID = ""
            app.auto = false
            ble.stopScan()
            if (ble.open) {
                app.lost("Disconnected", false)
                app.sensors.update()
            }
            return
        }
        check(app.foreground && !ble.open) { "Open Tracking and disconnect first" }
        when (op) {
            "scan" -> {
                check(!ble.scanning) { "Scan already running" }
                check(app.bluetooth() && (Build.VERSION.SDK_INT >= 31 || app.allowed(ACCESS_FINE_LOCATION))) {
                    "Grant Bluetooth and location permissions first"
                }
                app.auto = false
                complete = false
                choices = emptyList()
                scanID = id
                started = SystemClock.elapsedRealtime()
                ble.discover()
                check(ble.scanning) { "Could not start Bluetooth scan" }
                // Queue behind Ble.discover's stop on the main looper. A later
                // user scan must never supply results for an earlier request.
                app.handler.postDelayed({
                    if (scanID == id) {
                        complete = true
                        if (!ble.scanning && !ble.open && app.status == "Choose a receiver") {
                            choices = ble.results.toList()
                        }
                    }
                }, 15000)
            }
            "results", "connect" -> {
                check(scanID.isNotEmpty() && intent.getStringExtra("scan") == scanID && age < 120000) {
                    "Expired or replaced scan"
                }
                out.put("scanID", scanID)
                if (op == "results" && !complete) {
                    out.put("pending", true)
                    return
                }
                check(complete && choices.isNotEmpty() && !ble.scanning && choices == ble.results.toList()) {
                    "Scan interrupted, failed or empty"
                }
                if (op == "results") {
                    val devices = JSONArray()
                    for ((address, name) in choices) {
                        devices.put(JSONObject().put("id", address).put("name", name))
                    }
                    out.put("pending", false).put("devices", devices)
                } else {
                    val index = intent.getStringExtra("index")?.toIntOrNull() ?: error("Missing choice")
                    val address = choices.getOrNull(index)?.first ?: error("Invalid choice")
                    check(ble.results.containsKey(address)) { "Receiver no longer available" }
                    scanID = ""
                    app.connect(address)
                }
            }
            else -> error("Unknown request")
        }
    }
}
