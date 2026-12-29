package com.dcotz.dogtracking

import org.junit.Assert.*
import org.junit.Test

class ProtocolBoundaryTest {
    @Test
    fun radioOnlyReplacementMustAdvanceBothClocks() {
        val old = Clock(rx = 120, radio = 110, source = 100, packetId = 1)
        assertFalse(old.acceptsPosition(Clock(rx = 130, radio = 105)))
        assertFalse(old.acceptsPosition(Clock(rx = 130, radio = 110)))
        assertTrue(old.acceptsPosition(Clock(rx = 130, radio = 111)))
        assertFalse(old.acceptsPosition(Clock(rx = 130, source = 101, packetId = 1)))
        assertFalse(old.acceptsPosition(Clock(rx = 130, report = 100)))
        assertTrue(old.acceptsPosition(Clock(rx = 130, report = 101)))
    }

    @Test
    fun gpsModeEditPreservesUnknownFieldsAndRejectsAmbiguousInput() {
        val extra = Wire.msg(42, byteArrayOf(1, 2, 3))
        val enabled = Wire.num(13, 1)
        val command = Fields(enabled + extra).change(false, 42)
        val packet = requireNotNull(Fields(command).sub(1))
        assertEquals(42L, packet.fixed(2))
        val data = requireNotNull(packet.sub(4))
        assertEquals(6L, data[1])
        assertArrayEquals(extra + Wire.num(13, 0), data.sub(2)?.sub(34)?.raw(2))
        assertNull(Fields(enabled + enabled).mode())
        assertNull(Fields(enabled + Wire.num(3, 1)).mode())
        assertThrows(IllegalArgumentException::class.java) {
            Fields(enabled).change(false, BROADCAST)
        }
    }

    @Test
    fun signedCoordinatesRoundTripWithIndependentSourceFlag() {
        val t = 1700000000L
        val point = Point(-12.3456789, -1.2345678, Clock(rx = t, source = t))
        for (phone in listOf(false, true)) {
            val fields = Fields(Wire.position(point, phone))
            assertEquals(phone, fields.externalPosition)
            assertEquals(t, fields.fixed(7))
            assertEquals(point, fields.point(point.time))
        }
    }

    @Test
    fun hikingHealthSeparatesGpsAgeAndHandheldWriteAge() {
        val t = 1700000000L
        fun sample(age: Long) = Point(0.0, 1.0, Clock(rx = t, source = t - age))
        assertEquals("", health(true, sample(29), t - 120, t - 89, t))
        assertEquals("Stale GPS fix", health(true, sample(30), t, t, t))
        assertEquals("Phone write overdue", health(true, sample(1), t - 90, null, t))
        assertEquals("", health(false, sample(89), t - 120, null, t))
        assertEquals("Stale GPS fix", health(false, sample(90), t, null, t))
    }
}
