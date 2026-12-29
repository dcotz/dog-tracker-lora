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

// Edits run synchronously on the main thread. Replace profile entries on edit:
// live readings still belong to the original profile until the write succeeds.
class Settings(previous: Settings? = null) {
    val profiles: MutableList<Profile> = previous?.profiles?.toMutableList() ?: mutableListOf<Profile>()
    var selected: Long = previous?.selected ?: 0L
    var address: String = previous?.address.orEmpty()
    var receiver: String = previous?.receiver.orEmpty()
    var alerts: Boolean = previous?.alerts ?: false
    var offline: Boolean = previous?.offline ?: false
    val consent: MutableSet<String> = previous?.consent?.toMutableSet() ?: mutableSetOf<String>()
    val restore: MutableSet<String> = previous?.restore?.toMutableSet() ?: mutableSetOf<String>()
    val receiverCutoffs: MutableMap<String, Long> = previous?.receiverCutoffs?.toMutableMap() ?: mutableMapOf<String, Long>()
    val channels: MutableList<Channel> = previous?.channels?.toMutableList() ?: mutableListOf<Channel>()
}

/** One application-owned snapshot. Refuse replacement when parsing fails. */
class Store(context: Context) {
    private val file = AtomicFile(context.noBackupFilesDir.resolve("state.json"))
    private var settingsError = ""
    private var storageError = ""
    val error get() = storageError.ifBlank { settingsError }
    private var blocked = false
    private var settings = Settings()
    val profiles: List<Profile> get() = settings.profiles
    val selected get() = settings.selected
    val address get() = settings.address
    val receiver get() = settings.receiver
    val alerts get() = settings.alerts
    val offline get() = settings.offline
    val consent: Set<String> get() = settings.consent
    val restore: Set<String> get() = settings.restore
    val receiverCutoffs: Map<String, Long> get() = settings.receiverCutoffs
    val channels: List<Channel> get() = settings.channels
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
                settings.selected = root.optLong("selected")
                settings.address = root.optString("address")
                settings.receiver = root.optString("receiver")
                settings.offline = root.optBoolean("offline")
                settings.alerts = root.optBoolean("alerts")
                fun strings(k: String, into: MutableCollection<String>) {
                    root.optJSONArray(k)?.let { a ->
                        repeat(a.length()) { into.add(a.getString(it)) }
                    }
                }
                strings("restore", settings.restore)
                strings("consent", settings.consent)
                root.optJSONObject("receiverCutoffs")?.let { times ->
                    for (key in times.keys()) settings.receiverCutoffs[key] = times.getLong(key)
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
                    settings.profiles.add(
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
                    settings.channels.add(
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
            settings = Settings()
            storageError = "Storage unreadable. Original data preserved. Saving and GPS changes disabled."
        }
    }

    /** Publish preferences only after verifying the exact version-1 snapshot on disk. */
    fun commitSettings(edit: Settings.() -> Unit): Boolean {
        val candidate = Settings(settings).apply(edit)
        if (!write(candidate)) {
            // A routine later telemetry save must not dismiss this warning.
            settingsError = "Settings not applied. Check storage and retry the change."
            return false
        }
        settingsError = ""
        settings = candidate
        return true
    }

    fun save(): Boolean = write(settings)

    private fun write(snapshot: Settings): Boolean {
        if (blocked) return false
        return try {
            val people = JSONArray()
            for (p in snapshot.profiles) people.put(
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
                    .put("selected", snapshot.selected)
                    .put("address", snapshot.address)
                    .put("receiver", snapshot.receiver)
                    .put("alerts", snapshot.alerts)
                    .put("offline", snapshot.offline)
                    .put("restore", JSONArray(snapshot.restore))
                    .put("consent", JSONArray(snapshot.consent))
                    .put("receiverCutoffs", JSONObject(snapshot.receiverCutoffs))
                    .put("events", JSONArray(events))
                    .put(
                        "channels",
                        JSONArray(
                            snapshot.channels.map {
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
                if (snapshot !== settings) out.fd.sync()
                file.finishWrite(out)
            } catch (e: Exception) {
                file.failWrite(out)
                throw e
            }
            // AtomicFile can log a failed rename without throwing. Verify critical
            // edits only, so ordinary packet saves avoid the extra read.
            if (snapshot !== settings && !runCatching {
                    file.readFully().contentEquals(bytes)
                }.getOrDefault(false)) {
                // The commit outcome is unknown. Do not let a subsequent packet
                // overwrite a restoration record with the old in-memory copy.
                blocked = true
                storageError = "Cannot verify storage. Saving disabled. Check GPS settings before reconnecting."
                return false
            }
            storageError = ""
            true
        } catch (e: Exception) {
            storageError = "Could not save changes. Check free space."
            false
        }
    }
}
