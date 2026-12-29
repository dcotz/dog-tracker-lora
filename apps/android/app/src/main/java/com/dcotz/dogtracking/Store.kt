package com.dcotz.dogtracking

import android.content.Context
import android.util.AtomicFile
import org.json.JSONArray
import org.json.JSONObject

private fun JSONObject.longOrNull(k: String) = if (isNull(k)) null else getLong(k)

private fun JSONObject.real(k: String) = if (isNull(k)) null else getDouble(k)

private fun Clock.json() = JSONObject().put("rx", rx).put("radio", radio).put("source", source)
    .put("report", report).put("packetId", packetId)

private fun JSONObject.clock() = Clock(getLong("rx"), longOrNull("radio"), longOrNull("source"),
    longOrNull("report"), longOrNull("packetId"))

private fun Point.json() =
    JSONObject()
        .put("lat", lat)
        .put("lon", lon)
        .put("clock", time.json())
        .put("msl", msl)
        .put("hae", hae)

private fun JSONArray.objects() = (0 until length()).map { getJSONObject(it) }

/** One application-owned snapshot. Refuse replacement when parsing fails. */
class Store(context: Context) {
    private val file = AtomicFile(context.noBackupFilesDir.resolve("state.json"))
    var error = ""
    private var blocked = false
    val profiles = mutableListOf<Profile>()
    var selected = 0L
    var address = ""
    var receiver = ""
    var alerts = false
    var offline = false
    val consent = mutableSetOf<String>()
    val restore = mutableSetOf<String>()
    // Unix seconds keyed by Bluetooth address and local node ID, like consent.
    val receiverCutoffs = mutableMapOf<String, Long>()
    val channels = mutableListOf<Channel>()
    val chats = mutableMapOf<String, MutableList<Line>>()
    val events = mutableListOf<String>()

    fun history(key: String) = chats.getOrPut(key) { mutableListOf() }

    fun note(event: String) {
        events.add(0, date(now()) + "  " + event)
        if (events.size > 80) events.removeAt(events.lastIndex)
        save()
    }

    init {
        try {
            if (file.baseFile.exists() || file.baseFile.resolveSibling("state.json.bak").exists()) {
                val root = JSONObject(file.readFully().decodeToString())
                require(root.getInt("version") == 1)
                selected = root.optLong("selected")
                address = root.optString("address")
                receiver = root.optString("receiver")
                offline = root.optBoolean("offline")
                alerts = root.optBoolean("alerts")
                fun strings(k: String, into: MutableCollection<String>) {
                    root.optJSONArray(k)?.let { a ->
                        repeat(a.length()) { into.add(a.getString(it)) }
                    }
                }
                strings("restore", restore)
                strings("consent", consent)
                root.optJSONObject("receiverCutoffs")?.let { times ->
                    for (key in times.keys()) receiverCutoffs[key] = times.getLong(key)
                }
                strings("events", events)
                for (p in root.getJSONArray("profiles").objects()) {
                    val point =
                        p.optJSONObject("point")?.let {
                            Point(
                                    it.getDouble("lat"),
                                    it.getDouble("lon"),
                                    it.getJSONObject("clock").clock(),
                                    it.real("msl"),
                                    it.real("hae"),
                                )
                                .takeIf { fix -> fix.valid() }
                        }
                    val battery =
                        p.longOrNull("battery")?.let {
                            Battery(it, p.optJSONObject("sample")?.clock())
                        }
                    profiles.add(
                        Profile(
                            p.getLong("id"),
                            p.getString("name"),
                            p.getInt("kind").also { require(it in 0..2) },
                            p.getInt("color"),
                            p.optBoolean("visible", true),
                            point,
                            battery,
                            p.optBoolean("noFix"),
                        )
                    )
                }
                root.optJSONArray("channels")?.objects()?.forEach {
                    channels.add(
                        Channel(it.getInt("slot"), it.getString("name"), it.getString("key"))
                    )
                }
                val threads = root.getJSONObject("chats")
                for (key in threads.keys()) for (m in
                    threads.getJSONArray(key).objects().takeLast(100)) {
                    val state = m.getString("state").replace("Sending…", "Outcome unknown")
                    history(key)
                        .add(
                            Line(
                                m.getLong("sender"),
                                m.optLong("packet"),
                                m.getString("body"),
                                m.getLong("at"),
                                state,
                                m.optBoolean("unread"),
                            )
                        )
                }
            }
        } catch (e: Exception) {
            blocked = true
            consent.clear()
            address = ""
            error = "Storage unreadable. Original data preserved. Saving and GPS changes disabled."
        }
    }

    fun save(): Boolean {
        if (blocked) return false
        return try {
            val people = JSONArray()
            for (p in profiles) people.put(
                JSONObject()
                    .put("id", p.number)
                    .put("name", p.name)
                    .put("kind", p.kind)
                    .put("color", p.color)
                    .put("visible", p.visible)
                    .put("point", p.point?.json())
                    .put("battery", p.battery?.level)
                    .put("sample", p.battery?.time?.json())
                    .put("noFix", p.noFix)
            )
            val threads = JSONObject()
            for ((key, lines) in chats) {
                val a = JSONArray()
                for (m in lines.takeLast(100)) a.put(
                    JSONObject()
                        .put("sender", m.sender)
                        .put("packet", m.packet)
                        .put("body", m.body)
                        .put("at", m.at)
                        .put("state", m.state)
                        .put("unread", m.unread)
                )
                threads.put(key, a)
            }
            val bytes =
                JSONObject()
                    .put("version", 1)
                    .put("profiles", people)
                    .put("selected", selected)
                    .put("address", address)
                    .put("receiver", receiver)
                    .put("alerts", alerts)
                    .put("offline", offline)
                    .put("restore", JSONArray(restore))
                    .put("consent", JSONArray(consent))
                    .put("receiverCutoffs", JSONObject(receiverCutoffs))
                    .put("events", JSONArray(events))
                    .put(
                        "channels",
                        JSONArray(
                            channels.map {
                                JSONObject()
                                    .put("slot", it.slot)
                                    .put("name", it.name)
                                    .put("key", it.key)
                            }
                        ),
                    )
                    .put("chats", threads)
                    .toString()
                    .toByteArray()
            val out = file.startWrite()
            try {
                out.write(bytes)
                file.finishWrite(out)
            } catch (e: Exception) {
                file.failWrite(out)
                throw e
            }
            error = ""
            true
        } catch (e: Exception) {
            error = "Could not save changes. Check free space."
            false
        }
    }
}
