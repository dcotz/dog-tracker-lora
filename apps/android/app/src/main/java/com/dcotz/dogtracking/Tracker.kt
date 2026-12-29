package com.dcotz.dogtracking

import android.Manifest.permission.*
import android.app.Application
import android.bluetooth.BluetoothManager
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import kotlin.math.*

data class Recovery(
    val address: String,
    val node: Long,
    val firmware: String,
    val mode: Long?,
    val phone: Boolean,
    val since: Long = now(),
    var attempts: Int = 0,
)

/** Application lifetime session. A hike and all pending commands are deliberately volatile. */
class Tracker : Application() {
    val maps by lazy { Maps(this) }
    val store by lazy { Store(this) }
    val ble by lazy { Ble(this) }
    val sensors by lazy { Sensors(this) }
    val alerts by lazy { Alerts(this) }
    val handler = Handler(Looper.getMainLooper())
    var foreground = false
    var auto = true
    var fast = true
    var ready = false
    var status = "Disconnected"
    var gpsStatus = ""
    var session = 0
    var started = 0L
    var local = 0L
    var address = ""
    var firmware = ""
    var config: Fields? = null
    var hops = 3L
    var request = 0L
    var complete = false
    var count = 0
    var lastRecord = 0L
    var receiver: Point? = null
        private set
    var battery: Battery? = null
    // A failed revocation must not resume sharing on an in-process reconnect.
    // Only a new, verified user choice can release this receiver.
    private val paused = mutableSetOf<String>()
    val gpsPaused get() = identity in paused
    var phone = false
    var hike: Long? = null
    var recovery: Recovery? = null
    var lastWrite: Long? = null
    var guardTime = 0L
    var lastOffer = 0L
    var fetch = 0L
    var fetched = 0
    var fetchStatus = ""
    var lastText = ""
    var draftLine: Line? = null
    // Keep the last verified channel list readable offline. Never route drafts through it.
    val channels by lazy {
        sortedMapOf<Int, Channel>().apply { store.channels.forEach { put(it.slot, it) } }
    }
    val names = mutableMapOf<Long, String>()
    val senders = mutableSetOf<Long>()
    val identity
        get() = "$address/$local"

    val source
        get() = if (gpsPaused) "GPS paused" else if (phone) "Phone" else "Receiver"

    val origin
        get() = when {
            gpsPaused -> null
            phone -> sensors.point?.takeIf { it.fresh() }
            else -> receiver.takeIf { ready }
        }

    val usable
        get() = ready && request == 0L && !ble.busy && fetch == 0L

    val supported
        get() = ready && firmware == FIRMWARE && config?.mode() != null

    val selected
        get() = store.profiles.find { it.number == store.selected && it.number != local }

    val receiverName
        get() = names[local] ?: store.receiver

    val gpsWarning
        get() =
            if (gpsPaused) "Check storage and select GPS again. Restart uses saved consent."
            else if (phone) sensors.detail
            else if (!ready) "Handheld offline"
            else if (receiver == null && identity in store.receiverCutoffs)
                "Waiting for a new receiver GPS fix"
            else
                receiver?.let { "GPS ${age(it.time.source)} " + it.time.warning() }
                    ?: "No receiver fix"

    val healthLabel
        get() =
            hike?.let {
                val reason = health(phone, origin, it, lastWrite)
                when {
                    recovery != null -> "Hiking • Reconnecting ${recovery?.attempts}/4"
                    reason.isEmpty() -> "Hiking active"
                    else -> "Hiking degraded • $reason"
                }
            } ?: if (ready) "Inactive" else "Disconnected"

    fun name(n: Long) =
        (store.profiles.find { it.number == n }?.name ?: names[n])?.let { "$it · ${id(n)}" }
            ?: id(n)

    fun allowed(p: String) = checkSelfPermission(p) == PackageManager.PERMISSION_GRANTED

    fun bluetooth() =
        Build.VERSION.SDK_INT < 31 || (allowed(BLUETOOTH_CONNECT) && allowed(BLUETOOTH_SCAN))

    // Automatic startup is consumed once. Scanning and explicit cancellation always take priority.
    fun tick() {
        if (
            auto &&
                foreground &&
                bluetooth() &&
                !ble.open &&
                !ble.scanning &&
                runCatching {
                        getSystemService(BluetoothManager::class.java)?.adapter?.isEnabled == true
                    }
                    .getOrDefault(false)
        ) {
            auto = false
            if (store.address.isNotEmpty()) connect(store.address, true)
        }
        if (ble.open && !bluetooth()) lost("Bluetooth permission lost", false)
        if (request == 69421L && now() - lastRecord >= 30) lost("Directory stalled")
        if (fetch != 0L && now() - fetch >= 20) {
            fetch = 0
            fetchStatus = "Check incomplete • ${date(now())}"
        }
        if (phone && hike != null && !allowed(ACCESS_FINE_LOCATION))
            stop("Location permission lost")
    }

    fun connect(device: String, retry: Boolean = false) {
        if (ble.open || device.isBlank()) return
        auto = false
        address = device
        status = "Connecting…"
        ble.connect(device, if (retry) 15 else 45)
    }

    fun sync(directory: Boolean = false) {
        if (directory && (!usable || hike != null)) return
        request = if (directory) 69421 else if (fast) 69420 else 69422
        count = 0
        lastRecord = now()
        complete = false
        status = if (directory) "Downloading names…" else "Synchronising…"
        ble.limit(180)
        if (directory) {
            val token = session
            fun watchdog() {
                if (session != token || request != 69421L) return
                if (now() - lastRecord >= 30) lost("Directory stalled")
                else handler.postDelayed({ watchdog() }, 1000)
            }
            watchdog()
        }
        ble.send(Wire.num(3, request)) { if (it) ble.drain() else lost("Setup request failed") }
    }

    // A matching completion alone is insufficient: queued remote positions can follow it.
    fun empty() {
        if (request == 0L) {
            if (fetch != 0L) {
                fetch = 0
                fetchStatus = "$fetched new • ${date(now())}"
            }
            return
        }
        if (!complete || local == 0L) return
        val directory = request == 69421L
        ble.limit()
        request = 0
        if (directory) {
            status = "Connected • $count records"
            return
        }
        val old = recovery
        val mode = config?.mode()
        val approved = identity in store.consent && firmware == FIRMWARE && mode in listOf(0L, 2L)
        if (
            old != null &&
                (old.address != address ||
                    old.node != local ||
                    old.firmware != firmware ||
                    firmware.isBlank() ||
                    mode == null ||
                    mode != old.mode ||
                    approved != old.phone)
        ) {
            return lost("Handheld or GPS settings changed. Verify before restarting.", false)
        }
        val pendingLegacyRestore = identity in store.restore && identity !in store.receiverCutoffs
        val invalidate = !approved && (identity in store.consent || pendingLegacyRestore)
        val restored = identity in store.restore && mode == 1L
        val label = names[local] ?: ble.results[address]
            ?: if (store.address == address) store.receiver else "Handheld"
        val saved = store.commitSettings {
            if (invalidate) receiverCutoffs[identity] = now()
            if (restored) {
                restore.remove(identity)
                consent.remove(identity)
            }
            receiver = label
            address = this@Tracker.address
            channels.clear()
            channels.addAll(this@Tracker.channels.values)
        }
        if (!saved) {
            paused.add(identity)
            phone = false
            return lost("Receiver settings not saved. Check storage and reconnect.", false)
        }
        ready = true
        started = now()
        if (invalidate || gpsPaused) receiver = null
        phone = approved && !gpsPaused
        gpsStatus = when {
            gpsPaused -> "GPS paused. Choose a source to confirm."
            restored -> "Onboard GPS enabled"
            !approved && identity in store.restore -> "Check onboard GPS restoration"
            else -> ""
        }
        status = "Connected"
        recovery = null
        alerts.clear("tracking")
        if (old != null) store.note("Hike resumed • identity and GPS verified")
        sensors.update()
    }

    fun lost(reason: String, unexpected: Boolean = true) {
        val wasHiking = hike != null
        if (unexpected && wasHiking && ready && recovery == null) {
            recovery = Recovery(address, local, firmware, config?.mode(), phone)
            store.note(reason)
            val old = recovery
            handler.postDelayed({ if (recovery === old && old != null) alerts.outage() }, 60000)
        }
        session++
        val token = session
        ble.close()
        if (!ready) {
            channels.clear()
            store.channels.forEach { channels[it.slot] = it }
        }
        draftLine?.let {
            it.state = it.state.replace("Sending…", "Outcome unknown")
            store.save()
        }
        draftLine = null
        ready = false
        request = 0
        local = 0
        receiver = null
        battery = null
        config = null
        firmware = ""
        lastWrite = null
        lastOffer = 0
        hops = 3
        fetch = 0
        fetchStatus = ""
        gpsStatus = ""
        names.clear()
        senders.clear()
        status = reason
        val old = recovery
        if (unexpected && old != null && old.attempts < 4 && bluetooth()) {
            old.attempts++
            store.note("Reconnect ${old.attempts} • $reason")
            handler.postDelayed(
                {
                    if (session == token && recovery === old && hike != null)
                        connect(old.address, true)
                },
                (old.attempts - 1) * 3000L,
            )
        } else {
            recovery = null
            if (wasHiking) {
                stop(reason)
                if (unexpected || reason != "Disconnected") alerts.outage()
            }
        }
    }

    fun reset() {
        auto = false
        lost("Disconnected", false)
        phone = false
        val cutoff = now()
        val saved = store.commitSettings {
            address = ""
            receiver = ""
            for (key in consent) receiverCutoffs[key] = cutoff
            consent.clear()
        }
        if (saved) {
            ble.results.clear()
            paused.clear()
        } else {
            paused.addAll(store.consent)
            status = "Reset failed. Saved phone consent remains. Check storage and retry reset."
        }
        sensors.update()
    }

    fun start() {
        if (
            !usable || gpsPaused || hike != null || (phone && (origin == null || !allowed(ACCESS_FINE_LOCATION)))
        )
            return
        alerts.clear("tracking")
        hike = now()
        try {
            startForegroundService(Intent(this, HikeService::class.java))
            sensors.update()
            store.note("Hike started • $source")
        } catch (e: Exception) {
            stop("Cannot start service. Check permissions.")
        }
    }

    fun stop(reason: String = "Hike stopped") {
        if (hike == null) return
        hike = null
        alerts.clear("tracking")
        if (recovery != null) {
            recovery = null
            lost("Disconnected", false)
        }
        stopService(Intent(this, HikeService::class.java))
        sensors.update()
        store.note(reason)
        if (!ready) status = reason else gpsStatus = reason
    }

    // Persist restoration intent before disabling a GPS. Never copy another receiver's settings.
    fun choose(usePhone: Boolean): Boolean {
        if (!usable || hike != null || !supported) return false
        val mode = config?.mode() ?: return false
        val write = if (usePhone) mode == 1L else identity in store.restore && mode == 0L
        val bytes = if (write) {
            runCatching { config!!.change(!usePhone, local) }.getOrNull() ?: run {
                gpsStatus = "Cannot safely change configuration"
                return false
            }
        } else null
        val saved = store.commitSettings {
            if (usePhone) {
                consent.add(identity)
                if (write) restore.add(identity)
            } else {
                consent.remove(identity)
                receiverCutoffs[identity] = now()
            }
        }
        phone = false
        lastWrite = null
        lastOffer = 0
        receiver = null
        if (!saved) {
            paused.add(identity)
            gpsStatus = "Settings could not be saved. No GPS command sent."
            sensors.update()
            return false
        }
        paused.remove(identity)
        phone = usePhone && bytes == null
        sensors.update()
        if (bytes == null) {
            gpsStatus = if (usePhone) "Waiting for fresh GPS" else ""
            return true
        }
        ble.send(bytes) { ok ->
            lost(
                if (ok) "GPS change requested. Wait for reboot and Retry."
                else "GPS change failed. Retry to verify.",
                false,
            )
        }
        return true
    }

    // Clock for own automatic writes stays separate from the manual position rate guard.
    fun offer() {
        if (
            !phone ||
                !usable ||
                !supported ||
                (!foreground && hike == null) ||
                now() - lastOffer < 60 ||
                now() - guardTime < 11 ||
                identity !in store.consent
        )
            return
        val p = origin ?: return
        lastOffer = now()
        guardTime = now()
        ble.send(Wire.packet(local, 3, Wire.position(p, true))) {
            if (it) {
                lastWrite = now()
                gpsStatus = "Phone fix accepted by handheld"
            } else lost("GPS write failed")
        }
    }

    fun checkMessages() {
        if (!usable) return
        fetch = now()
        fetched = 0
        fetchStatus = "Checking…"
        ble.drain()
    }

    fun send(channel: Channel, text: String, fix: Point? = null) {
        if (
            !usable ||
                channels[channel.slot] != channel ||
                text.isBlank() ||
                text.toByteArray().size > 200
        )
            return
        if (fix != null && (gpsPaused || !fix.fresh() || now() - guardTime < 11)) return
        val line = Line(0, 0, text, now(), "Sending…", false)
        append(channel, line)
        draftLine = line
        val token = session
        ble.send(Wire.packet(BROADCAST, 1, text.toByteArray(), channel.slot, hops)) { ok ->
            line.state = if (ok) "Sent to handheld" else "Text failed"
            if (
                fix != null && session == token && channels[channel.slot] == channel && fix.fresh()
            ) {
                guardTime = now()
                line.state += " • Position Sending…"
                store.save()
                ble.send(Wire.packet(BROADCAST, 3, Wire.position(fix, phone), channel.slot, hops)) {
                    line.state =
                        line.state.replace("Sending…", if (it) "sent to handheld" else "failed")
                    draftLine = null
                    store.save()
                }
            } else {
                if (fix != null) line.state += " • Position cancelled"
                draftLine = null
                store.save()
            }
        }
    }

    private fun append(c: Channel, l: Line) {
        val lines = store.history(c.key)
        lines.add(l)
        if (lines.size > 100) lines.removeAt(0)
        store.save()
    }

    private fun incoming(m: Mesh) {
        val channel = channels[m.slot] ?: return
        if (m.from == local || local == 0L) return
        val lines = store.history(channel.key)
        if (m.packet != 0L && lines.any { it.packet == m.packet && it.sender == m.from }) return
        val text = m.bytes.decodeToString(throwOnInvalidSequence = true)
        if (text.isBlank()) return
        val t = credible(m.rx, now(), 300)
        val catchup = !ready || request != 0L
        append(
            channel,
            Line(
                m.from,
                m.packet,
                text,
                t ?: now(),
                (if (catchup) "Catch-up • " else "") +
                    if (t != null) "Radio RX" else "Phone import",
                true,
            ),
        )
        if (fetch != 0L) fetched++
        if (hike != null) {
            val why =
                when {
                    foreground -> "Foreground"
                    catchup -> "Setup"
                    fetch != 0L -> "Manual fetch"
                    else -> alerts.message(channel, name(m.from), text)
                }
            lastText =
                date(now()) + " • " + (if (foreground) "Foreground" else "Background") + " • " + why
        }
    }

    fun frame(bytes: ByteArray) {
        try {
            decode(Fields(bytes))
        } catch (e: Exception) {
            // Invalid payloads cannot supply a new fix. Setup still requires matching completion.
            if (!ready) status = "Ignoring malformed setup frame"
        }
    }

    // Apply the same gate to cached NodeInfo and live POSITION_APP frames.
    // Reboots may strip the external flag. A newer import or RX time alone
    // cannot establish that the receiver acquired a post-switch GPS fix.
    private fun receiveHandheld(position: Fields, clock: Clock) {
        if (gpsPaused || position.externalPosition) return
        val point = position.point(clock)
        val cutoff = store.receiverCutoffs[identity]
        if (cutoff != null) {
            val fix = clock.source ?: return
            if (fix <= cutoff) return
        }
        if (receiver?.time?.accepts(clock) == false) return
        receiver = point
    }

    private fun decode(f: Fields) {
        if (f[8] == 1L) return lost("Receiver rebooted")
        f.sub(3)?.get(1)?.let {
            if (local != 0L && local != it) return lost("Identity changed", false)
            if (it !in 1 until BROADCAST || ready) return lost("Unexpected identity")
            local = it
            channels.clear()
        }
        f.sub(13)?.text(1)?.let { firmware = it }
        f.sub(5)?.let { cfg ->
            cfg.sub(2)?.let {
                if (ready) return lost("GPS configuration changed", false)
                config = it
            }
            cfg.sub(6)?.get(8)?.takeIf { it in 1..7 }?.let { hops = it }
        }
        f.sub(10)?.let {
            val slot = (it[1] ?: 0L).toInt()
            if (slot !in 0..7 || local == 0L) return
            val role = it[3]
            if (role == 1L || role == 2L) {
                val name = it.sub(2)?.text(3) ?: if (role == 1L) "Primary" else "Secondary"
                channels[slot] = Channel(slot, name, "$local/$slot/${it.fingerprint()}")
            } else channels.remove(slot)
        }
        f.sub(4)?.let { n ->
            val number = n[1] ?: return
            n.sub(2)?.text(3)?.let { names[number] = it }
            count++
            lastRecord = now()
            if (number == local && !ready) {
                n.sub(6)?.get(1)?.let { battery = Battery(it, null) }
                n.sub(3)?.let { position ->
                    val t = now()
                    receiveHandheld(position, Clock(t, source = credible(position.fixed(7), t)))
                }
            }
        }
        if (request != 0L && f[7] == request) complete = true
        val m = f.sub(2)?.mesh() ?: return
        if (m.port == 1L) return incoming(m)
        if (m.port !in listOf(3L, 4L, 67L)) return
        if (m.bytes.isEmpty()) return
        val data = Fields(m.bytes)
        if (m.port == 4L) {
            data.text(3)?.let { names[m.from] = it }
            return
        }
        val own = m.from == local
        if (!own && (!ready || request != 0L)) return
        val profile = store.profiles.find { it.number == m.from }
        val t = now()
        val clock = Clock(t, credible(m.rx, t), credible(data.fixed(if (m.port == 3L) 7 else 1), t))
        if (m.port == 67L) {
            val b = Battery(data.sub(2)?.get(1) ?: return, clock)
            if (own) {
                if (battery?.time?.accepts(clock) != false) battery = b
                return
            }
            if (profile == null || profile.battery?.time?.accepts(clock) == false) return
            profile.battery = b
        } else {
            if (own) return receiveHandheld(data, clock)
            val report = data.fixed(4)
            if ((m.rx ?: 0L) > t + 30 || (data.fixed(7) ?: 0L) > t + 30 ||
                (clock.source == null && (report ?: 0L) > t + 30)) return
            val remote = clock.copy(report = credible(report, t), packetId = m.packet.takeIf { it != 0L })
            val p = data.point(remote)
            senders.add(m.from)
            if (profile == null) return
            val old = profile.point?.time
            if (p == null && old?.accepts(clock) == false) return
            if (p != null && old?.acceptsPosition(remote) == false) return
            profile.noFix = p == null
            if (p != null) profile.point = p
        }
        store.save()
    }
}
