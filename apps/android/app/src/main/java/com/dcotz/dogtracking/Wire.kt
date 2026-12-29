package com.dcotz.dogtracking

import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.MessageDigest
import kotlin.math.roundToLong

// Bounded FromRadio parser. Keep raw field slices for lossless PositionConfig editing.
class Fields(private val bytes: ByteArray) {
    private val numbers = mutableMapOf<Int, Long>()
    private val fixed = mutableMapOf<Int, Long>()
    private val messages = mutableMapOf<Int, ByteArray>()
    private var modeRange: IntRange? = null
    private var canEdit = true

    init {
        val b = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
        fun read(): Long {
            var result = 0L
            for (shift in 0..63 step 7) {
                val next = b.get().toInt() and 255
                require(shift < 63 || next <= 1)
                result = result or ((next.toLong() and 127) shl shift)
                if (next < 128) return result
            }
            error("Bad varint")
        }
        while (b.hasRemaining()) {
            val start = b.position()
            val tag = read()
            require(tag in 8..BROADCAST)
            val num = (tag ushr 3).toInt()
            val type = tag.toInt() and 7
            if (num in listOf(3, 4, 13) && (type != 0 || num in numbers)) canEdit = false
            when (type) {
                0 -> numbers[num] = read()
                1 -> b.long
                2 -> {
                    val length = read()
                    require(length in 0..b.remaining().toLong())
                    messages[num] = ByteArray(length.toInt()).also { b.get(it) }
                }
                5 -> fixed[num] = b.int.toLong() and BROADCAST
                else -> error("Unsupported field")
            }
            if (num == 13) modeRange = start until b.position()
        }
    }

    operator fun get(n: Int) = numbers[n]

    fun fixed(n: Int) = fixed[n]

    fun raw(n: Int) = messages[n]

    fun sub(n: Int) = raw(n)?.let(::Fields)

    fun text(n: Int) =
        raw(n)?.decodeToString(throwOnInvalidSequence = true)?.trim()?.ifBlank { null }

    fun fingerprint() =
        MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }

    fun mode(): Long? =
        (get(13) ?: 0L).takeIf {
            bytes.isNotEmpty() &&
                canEdit &&
                it in 0..2 &&
                (get(3) ?: 0) == 0L &&
                (get(4) ?: 0) == 0L
        }

    fun change(enable: Boolean, local: Long): ByteArray {
        require(mode() == (if (enable) 0L else 1L) && local in 1 until BROADCAST)
        val other =
            modeRange?.let {
                bytes.copyOfRange(0, it.first) + bytes.copyOfRange(it.last + 1, bytes.size)
            } ?: bytes
        return Wire.packet(
            local,
            6,
            Wire.msg(34, Wire.msg(2, other + Wire.num(13, if (enable) 1 else 0))),
        )
    }

    // Position.location_source is independent of the GPS timestamp (field 7).
    val externalPosition: Boolean
        get() = get(5) == 3L

    fun point(clock: Clock): Point? {
        if (get(18) == 1L) return null
        val lat = fixed(1)?.toInt() ?: return null
        val lon = fixed(2)?.toInt() ?: return null
        val height = get(3)?.toInt()?.toDouble()
        val ellipsoid = get(9)?.let { ((it ushr 1) xor -(it and 1)).toDouble() }
        return Point(
                lat / 1e7,
                lon / 1e7,
                clock,
                height.takeUnless { get(18) == 2L },
                ellipsoid.takeUnless { get(18) == 2L },
            )
            .takeIf { it.valid() }
    }

    fun mesh(): Mesh? {
        val from = fixed(1)?.takeIf { it in 1 until BROADCAST } ?: return null
        if (get(14) == 1L || get(21) == 5L || raw(5) != null) return null
        val data = sub(4) ?: return null
        val body = data.raw(2) ?: return null
        val port = data[1] ?: return null
        if (port == 1L && (fixed(2) != BROADCAST || get(17) == 1L || body.size !in 1..233))
            return null
        val slot = get(3) ?: 0
        if (slot !in 0..7) return null
        return Mesh(from, port, body, slot.toInt(), fixed(6) ?: 0, fixed(7))
    }
}

data class Mesh(
    val from: Long,
    val port: Long,
    val bytes: ByteArray,
    val slot: Int,
    val packet: Long,
    val rx: Long?,
)

object Wire {
    private fun variable(value: Long): ByteArray {
        val out = ByteArrayOutputStream()
        var v = value
        while (v >= 128) {
            out.write(v.toInt() or 128)
            v = v ushr 7
        }
        out.write(v.toInt())
        return out.toByteArray()
    }

    fun num(n: Int, v: Long) = variable(n * 8L) + variable(v)

    fun msg(n: Int, b: ByteArray) = variable(n * 8L + 2) + variable(b.size.toLong()) + b

    fun fixed(n: Int, v: Long) =
        variable(n * 8L + 5) +
            ByteBuffer.allocate(4).order(ByteOrder.LITTLE_ENDIAN).putInt(v.toInt()).array()

    fun packet(
        dest: Long,
        port: Long,
        payload: ByteArray,
        slot: Int = 0,
        hops: Long = 3,
    ): ByteArray {
        require(payload.size <= 233 && slot in 0..7)
        val route = if (dest == BROADCAST) num(3, slot.toLong()) + num(9, hops) else byteArrayOf()
        return msg(1, fixed(2, dest) + route + msg(4, num(1, port) + msg(2, payload)))
    }

    fun position(p: Point, phone: Boolean): ByteArray {
        val t = requireNotNull(p.time.source)
        return fixed(1, (p.lat * 1e7).roundToLong()) +
            fixed(2, (p.lon * 1e7).roundToLong()) +
            fixed(4, t) +
            num(5, if (phone) 3 else 2) +
            fixed(7, t) +
            num(23, 32)
    }
}
