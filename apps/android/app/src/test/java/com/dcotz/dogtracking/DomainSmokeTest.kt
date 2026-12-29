package com.dcotz.dogtracking

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** Fast checks of production domain code without framework stubs, a device or a radio. */
class DomainSmokeTest {
    @Test
    fun nodeIdsPreserveUnsignedValuesAndLeadingZeroes() {
        // IDs with the top bit set are valid. A signed Int conversion would lose them.
        assertEquals(4294967294L, node(" !FFFFFFFE "))
        assertEquals("!fffffffe", id(4294967294L))
        assertEquals(42L, node("0000002a"))
        assertEquals("!0000002a", id(42L))
    }

    @Test
    fun reservedAndMalformedIdsCannotIdentifyATracker() {
        for (input in listOf("!00000000", "!ffffffff", "123", "123456789", "!0000000g")) {
            assertNull(input, node(input))
        }
    }

    @Test
    fun elapsedTimeChangesUnitsOnlyAtTheBoundary() {
        assertEquals("0s", elapsed(-1))
        assertEquals("59s", elapsed(59))
        assertEquals("1min", elapsed(60))
        assertEquals("59min", elapsed(3599))
        assertEquals("1hr", elapsed(3600))
        assertEquals("2hrs", elapsed(7200))
        assertEquals("1d", elapsed(86400))
        assertEquals("1wk", elapsed(604800))
        assertEquals("1mo", elapsed(2592000))
    }

    @Test
    fun recentReceiptDoesNotHideAStaleFix() {
        // P04/P05: use a fixed clock so a slow machine cannot move the 90 s boundary.
        val t = 1_700_000_000L
        val report = Clock(rx = t, radio = t - 10, source = t - 89)
        assertEquals("", report.warning(t))
        assertEquals("Stale GPS fix", report.warning(t + 1))
        assertEquals("Stale GPS fix", report.copy(source = t - 240).warning(t))
        assertEquals("Fix time unknown", report.copy(source = null).warning(t))
    }
}
