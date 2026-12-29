package com.dcotz.dogtracking

import java.text.DateFormat
import java.util.Date
import java.util.Locale
import kotlin.math.*

const val BROADCAST = 4294967295L
const val FIRMWARE = "2.7.26.54e0d8d"

fun now() = System.currentTimeMillis() / 1000

fun id(n: Long) = "!%08x".format(n)

fun node(s: String) =
    s.trim()
        .removePrefix("!")
        .takeIf { it.matches(Regex("[a-fA-F0-9]{8}")) }
        ?.toLong(16)
        ?.takeIf { it in 1 until BROADCAST }

fun credible(seconds: Long?, imported: Long, future: Long = 30) =
    seconds?.takeIf { it in 1577836800..(imported + future) }

fun date(t: Long) = DateFormat.getDateTimeInstance().format(Date(t * 1000))

fun elapsed(s: Long) =
    when {
        s < 60 -> "${max(0,s)}s"
        s < 3600 -> "${s/60}min"
        s < 7200 -> "1hr"
        s < 86400 -> "${s/3600}hrs"
        s < 604800 -> "${s/86400}d"
        s < 2592000 -> "${s/604800}wk"
        else -> "${s/2592000}mo"
    }

fun age(t: Long?) = t?.let { elapsed(now() - it) + " ago" } ?: "unknown"

data class Clock(
    val rx: Long = now(),
    val radio: Long? = null,
    val source: Long? = null,
    val report: Long? = null,
    val packetId: Long? = null,
) {
    // Remote positions only. Report time helps order packets without inventing a fix.
    fun acceptsPosition(next: Clock): Boolean {
        if (packetId != null && packetId == next.packetId) return false
        val previous = source ?: report
        val incoming = next.source ?: next.report
        if (previous != null && incoming != null) return incoming > previous
        val baseline = previous ?: radio ?: return true
        val candidate = incoming ?: next.radio ?: return false
        return candidate > baseline && (incoming != null || radio == null || candidate > radio)
    }

    fun accepts(next: Clock): Boolean {
        if (source != null && next.source != null && next.source != source)
            return next.source > source
        return radio == null || next.radio == null || next.radio >= radio
    }

    fun warning(t: Long = now()) =
        when {
            source != null && t - source >= 90 -> "Stale GPS fix"
            radio != null && t - radio >= 90 -> "Stale radio report"
            t - rx >= 90 -> "Stale report"
            source == null -> "Fix time unknown"
            else -> ""
        }

    fun details(label: String) =
        "Phone RX ${age(rx)} · Radio RX ${age(radio)}\n$label ${age(source)}"
}

data class Point(
    val lat: Double,
    val lon: Double,
    val time: Clock = Clock(),
    val msl: Double? = null,
    val hae: Double? = null,
    val accuracy: Float? = null,
) {
    fun valid() = abs(lat) <= 90 && abs(lon) <= 180 && (lat != 0.0 || lon != 0.0)

    fun fresh() = valid() && time.source?.let { now() - it in 0..29 } == true

    fun coords() = "%.7f,%.7f".format(Locale.US, lat, lon)

    fun distance(b: Point): Double {
        val a = Math.toRadians(lat)
        val c = Math.toRadians(b.lat)
        val h =
            sin((c - a) / 2).pow(2) + cos(a) * cos(c) * sin(Math.toRadians(b.lon - lon) / 2).pow(2)
        return 12742000 * asin(sqrt(h.coerceIn(0.0, 1.0)))
    }

    fun bearing(b: Point): Double? {
        if (distance(b) < 0.5) return null
        val a = Math.toRadians(lat)
        val c = Math.toRadians(b.lat)
        val d = Math.toRadians(b.lon - lon)
        return (Math.toDegrees(atan2(sin(d) * cos(c), cos(a) * sin(c) - sin(a) * cos(c) * cos(d))) +
            360) % 360
    }

    fun height(b: Point): String {
        val metres =
            when {
                msl != null && b.msl != null -> b.msl - msl
                hae != null && b.hae != null -> b.hae - hae
                else -> return "Unavailable"
            }.roundToInt()
        return if (metres > 0) "+$metres m above" else if (metres < 0) "$metres m below" else "0 m"
    }
}

fun distanceLabel(m: Double) =
    if (m < 1000) "${m.roundToInt()} m" else "%.2f km".format(Locale.US, m / 1000)

data class Battery(val level: Long, val time: Clock?) {
    fun label() = if (level > 100) "Powered" else "$level%"
}

data class Profile(
    val number: Long,
    var name: String,
    val kind: Int,
    var color: Int,
    var visible: Boolean = true,
    var point: Point? = null,
    var battery: Battery? = null,
    var noFix: Boolean = false,
)

data class Channel(val slot: Int, val name: String, val key: String)

data class Line(
    val sender: Long,
    val packet: Long,
    val body: String,
    val at: Long,
    var state: String,
    var unread: Boolean,
)

fun health(phone: Boolean, fix: Point?, start: Long, write: Long?, t: Long = now()) =
    when {
        fix == null -> "No position"
        fix.time.source == null -> "Fix time unknown"
        t - fix.time.source >= (if (phone) 30 else 90) -> "Stale GPS fix"
        phone && t - (write ?: start) >= 90 -> "Phone write overdue"
        else -> ""
    }
