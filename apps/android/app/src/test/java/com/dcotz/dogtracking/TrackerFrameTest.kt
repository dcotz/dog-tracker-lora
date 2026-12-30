package com.dcotz.dogtracking

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/** Replay the same FromRadio bytes as the other clients, without building them with Wire. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [27], application = Tracker::class)
class TrackerFrameTest {
    private val a = 0x20000001L
    private val b = 0x20000002L
    private val channel = Channel(1, "Example", "synthetic/1")
    private lateinit var app: Tracker
    private val dog get() = app.store.profiles.first()
    private val frames by lazy {
        val stream = requireNotNull(javaClass.getResourceAsStream("/frames.json"))
        JSONObject(stream.bufferedReader().use { it.readText() })
    }

    private fun bytes(name: String): ByteArray {
        val hex = frames.getJSONObject(name).getString("fromRadioHex")
        require(hex.length % 2 == 0)
        return hex.chunked(2).map { it.toInt(16).toByte() }.toByteArray()
    }

    private fun receive(name: String) = app.frame(bytes(name))

    @Before
    fun connected() {
        app = RuntimeEnvironment.getApplication() as Tracker
        app.local = 0x10000001L
        app.ready = true
        assertTrue(app.store.commitSettings {
            profiles.add(Profile(a, "Demo", 0, 0xff228844.toInt()))
            profiles.add(Profile(b, "Demo", 1, 0xff112233.toInt(), visible = false))
            selected = b
            channels.add(channel)
        })
        app.channels[1] = channel
    }

    @Test
    fun stationaryReportsAdvanceOnlyOnNewFixAndIdsArePerSender() {
        receive("first")
        val first = requireNotNull(dog.point)
        assertEquals(0.0, first.lat, 0.0000001)
        assertEquals(1.0, first.lon, 0.0000001)
        assertEquals(0.0, first.msl)
        assertEquals(1699999999L, first.time.source)
        assertEquals(1700000000L, first.time.radio)
        assertEquals(11L, first.time.packetId)
        receive("replay")
        assertSame(first, dog.point)
        receive("same-id-other-node")
        assertEquals(1.001, requireNotNull(app.store.profiles.last().point).lon, 0.0000001)
        assertSame(first, dog.point)
        receive("stationary-new-fix")
        val next = requireNotNull(dog.point)
        assertEquals(12L, next.time.packetId)
        assertEquals(1700000029L, next.time.source)
        assertEquals(first.coords(), next.coords())
    }

    @Test
    fun invalidReportsKeepLastPointAndTwoDimensionalFixDropsAltitude() {
        receive("equator")
        val point = requireNotNull(dog.point)
        assertNull(point.msl)
        for (name in listOf("unset", "invalid-latitude", "no-fix")) {
            val mesh = requireNotNull(Fields(bytes(name)).sub(2)?.mesh())
            assertNull(name, Fields(mesh.bytes).point(point.time))
            receive(name)
            assertTrue(name, dog.noFix)
            assertSame(name, point, dog.point)
        }
        receive("first")
        assertFalse(dog.noFix)
        assertEquals(11L, dog.point?.time?.packetId)
    }

    @Test
    fun newTwoDimensionalFixClearsBothSavedHeights() {
        fun deliver(fixType: Long, stamp: Long, latitude: Long) {
            // Keep both height fields in the 2D payload too. Neither the old
            // heights nor these newly reported values may survive a 2D fix.
            val position = Wire.fixed(1, latitude) + Wire.fixed(2, 10000000) +
                Wire.num(3, 80) + Wire.num(9, 202) + // HAE 101 encoded as sint32
                Wire.fixed(7, stamp) + Wire.num(18, fixType)
            val data = Wire.num(1, 3) + Wire.msg(2, position)
            app.frame(Wire.msg(2, Wire.fixed(1, a) + Wire.msg(4, data) + Wire.fixed(6, stamp)))
        }

        deliver(3, 1700000000, 10000000)
        val first = requireNotNull(dog.point)
        assertEquals(80.0, first.msl)
        assertEquals(101.0, first.hae)
        assertEquals(first, Store(app).profiles.first().point)

        deliver(2, 1700000010, 20000000)
        val next = requireNotNull(dog.point)
        assertEquals(2.0, next.lat, 0.0000001)
        assertEquals(1700000010L, next.time.source)
        assertFalse(dog.noFix)
        assertNull(next.msl)
        assertNull(next.hae)
        assertEquals("Unavailable", first.height(next))
        assertEquals(next, Store(app).profiles.first().point)
    }

    @Test
    fun lateImportsCannotReplaceDatedPosition() {
        receive("dated")
        val accepted = requireNotNull(dog.point)
        assertEquals(1699999980L, accepted.time.source)
        for (name in listOf("older-fix", "undated", "same-fix-later-rx")) {
            receive(name)
            assertSame(name, accepted, dog.point)
        }
        assertEquals(accepted, Store(app).profiles.first().point)
    }

    @Test
    fun batteryAndPositionClocksStayIndependent() {
        receive("missing-battery")
        assertNull(dog.battery)
        receive("zero-battery")
        assertEquals("0%", dog.battery?.label())
        receive("full-battery")
        assertEquals("100%", dog.battery?.label())
        receive("external-power")
        val power = requireNotNull(dog.battery)
        assertEquals("Powered", power.label())
        assertEquals(1700000003L, power.time?.source)
        receive("first")
        receive("missing-battery")
        assertSame(power, dog.battery)
        assertEquals(1699999999L, dog.point?.time?.source)
        val restored = Store(app)
        assertEquals(app.store.profiles, restored.profiles)
        assertEquals(b, restored.selected)
        assertFalse(restored.profiles.last().visible)
    }

    @Test
    fun onlyGroupTextIsRetainedAndReplaysStayIsolatedByChannel() {
        receive("group")
        receive("repeated-text")
        receive("direct")
        assertEquals(1, app.store.history(channel.key).size)
        val line = app.store.history(channel.key).single()
        assertEquals("Caffè ☕", line.body)
        assertEquals(a, line.sender)
        assertEquals(51L, line.packet)
        assertTrue(line.unread)
        assertNull(Fields(bytes("direct")).sub(2)?.mesh())
        app.channels[1] = channel.copy(key = "different/1")
        receive("group")
        val restored = Store(app)
        assertEquals(line, restored.history(channel.key).single())
        assertEquals(line.body, restored.history("different/1").single().body)
    }

    @Test
    fun setupIgnoresLiveProfileUpdatesButLabelsCatchUp() {
        app.request = 69420
        receive("first")
        receive("full-battery")
        receive("group")
        assertNull(dog.point)
        assertNull(dog.battery)
        assertTrue(app.store.history(channel.key).single().state.startsWith("Catch-up"))
        app.request = 0
        receive("first")
        assertNotNull(dog.point)
    }

    @Test
    fun truncatedFramesCannotPartiallyApplyOrBlockTheNextReport() {
        val frame = bytes("first")
        for (size in 0 until frame.size) app.frame(frame.copyOf(size))
        assertNull(dog.point)
        assertTrue(app.ready)
        app.frame(frame)
        assertEquals(11L, dog.point?.time?.packetId)
    }

    @Test
    fun sharedStateAfterEveryPacket() {
        val stream = requireNotNull(javaClass.getResourceAsStream("/contract.json"))
        val contract = JSONObject(stream.bufferedReader().use { it.readText() })
        val second = Channel(2, "Two", "synthetic/2")
        app.channels[2] = second
        val steps = contract.getJSONArray("steps")
        assertEquals(18, steps.length())

        fun position(point: Point?) = point?.let {
            listOf(it.time.packetId, Math.round(it.lat * 1e7), Math.round(it.lon * 1e7),
                it.msl?.toLong(), it.time.source, it.time.radio)
        }

        for (index in 0 until steps.length()) {
            val step = steps.getJSONObject(index)
            val name = step.getString("frame")
            val extra = contract.getJSONObject("extra")
            if (extra.has(name)) {
                app.frame(extra.getString(name).chunked(2).map { it.toInt(16).toByte() }.toByteArray())
            } else {
                receive(name)
            }

            fun expectedRow(table: String, key: String): List<Long?>? {
                if (step.isNull(key)) return null
                val row = contract.getJSONObject(table).getJSONArray(step.getString(key))
                return List(row.length()) { if (row.isNull(it)) null else row.getLong(it) }
            }

            val counts = step.getJSONArray("channels")
            val expected = listOf(expectedRow("positions", "a"), expectedRow("positions", "b"),
                expectedRow("batteries", "battery"), null,
                List(2) { slot -> List(counts.getInt(slot)) { a to contract.getString("text") } })
            val peer = app.store.profiles.last()
            val actual = listOf(position(dog.point), position(peer.point),
                dog.battery?.let { listOf(it.level, it.time?.source, it.time?.radio) }, peer.battery,
                listOf(channel, second).map { c -> app.store.history(c.key).map { it.sender to it.body } })
            assertEquals(name, expected, actual)
        }
    }
}
