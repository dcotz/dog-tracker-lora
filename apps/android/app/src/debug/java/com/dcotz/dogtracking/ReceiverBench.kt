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
