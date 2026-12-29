package com.dcotz.dogtracking

import android.os.Looper
import java.util.concurrent.TimeUnit
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.LooperMode

/** Drive the real session decisions without scanning, opening GATT or starting a hike service. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [27], application = Tracker::class)
@LooperMode(LooperMode.Mode.PAUSED)
class RecoveryTest {
    private lateinit var app: Tracker
    private val radio = 0x10000001L
    private val address = "02:00:00:00:00:01"

    @Before
    fun connected() {
        app = RuntimeEnvironment.getApplication() as Tracker
        app.auto = false
        app.local = radio
        app.address = address
        app.firmware = FIRMWARE
        app.config = Fields(Wire.num(13, 1))
        app.ready = true
    }

    // Only simulate the incoming handshake. A completion for a previous request
    // must not commit a new receiver identity or clear pending restoration.
    private fun handshake(number: Long = radio, mode: Long = 1) {
        app.request = 69420
        app.complete = false
        app.frame(Wire.msg(3, Wire.num(1, number)))
        app.frame(Wire.msg(13, Wire.msg(1, FIRMWARE.toByteArray())))
        app.frame(Wire.msg(5, Wire.msg(2, Wire.num(13, mode))))
        app.frame(Wire.num(7, 69420))
        app.empty()
    }

    @Test
    fun lossDuringHikeResumesOnlyAfterVerifiedIdentity() {
        app.hike = 123L
        app.lost("Signal lost")
        assertFalse(app.ready)
        assertEquals(1, app.recovery?.attempts)
        assertEquals(radio, app.recovery?.node)
        handshake()
        assertTrue(app.ready)
        assertNull(app.recovery)
        assertEquals(123L, app.hike)
        assertFalse(app.phone)
    }

    @Test
    fun differentHandheldEndsRecovery() {
        app.hike = 123L
        app.lost("Signal lost")
        handshake(number = radio + 1)
        assertFalse(app.ready)
        assertNull(app.hike)
        assertNull(app.recovery)
        assertTrue(app.status.contains("changed"))
    }

    @Test
    fun gpsModeChangeCannotResumeAnOldHike() {
        app.hike = 123L
        app.lost("Signal lost")
        handshake(mode = 0)
        assertFalse(app.ready)
        assertNull(app.hike)
        assertNull(app.recovery)
    }

    @Test
    fun userStopCancelsQueuedReconnect() {
        app.hike = 123L
        app.lost("Signal lost")
        assertNotNull(app.recovery)
        app.stop()
        val session = app.session
        shadowOf(Looper.getMainLooper()).idleFor(61, TimeUnit.SECONDS)
        assertEquals(session, app.session)
        assertNull(app.recovery)
        assertNull(app.hike)
        assertFalse(app.ble.open)
        assertEquals("Hike stopped", app.status)
    }

    @Test
    fun interruptedSubmissionIsNeverRestoredAsSent() {
        val line = Line(0, 0, "Demo", 1700000000, "Sending…", false)
        app.store.history("demo").add(line)
        assertTrue(app.store.save())
        assertEquals("Outcome unknown", Store(app).history("demo").single().state)
        app.draftLine = line
        app.lost("Signal lost")
        assertNull(app.draftLine)
        assertNull(app.recovery)
        assertEquals("Outcome unknown", line.state)
        assertEquals(line, Store(app).history("demo").single())
    }

    @Test
    fun unreadableSnapshotIsPreservedAndBlocksGpsChanges() {
        // Write only to Robolectric's fresh application sandbox before lazy Store initialisation.
        val file = app.noBackupFilesDir.resolve("state.json")
        file.writeText("{broken")
        assertTrue(app.store.error.isNotEmpty())
        assertFalse(app.choose(true))
        assertTrue(app.gpsPaused)
        assertFalse(app.phone)
        assertFalse(app.store.save())
        assertEquals("{broken", file.readText())
    }

    @Test
    fun restoreIntentSurvivesUntilMatchingCompletionConfirmsGpsEnabled() {
        val key = app.identity
        assertTrue(app.store.commitSettings {
            restore.add(key)
            receiverCutoffs[key] = 1700000000
        })
        app.lost("Disconnected", false)
        app.request = 69420
        app.frame(Wire.num(7, 69422))
        app.empty()
        assertFalse(app.complete)
        assertTrue(key in Store(app).restore)
        handshake()
        assertTrue(app.ready)
        assertFalse(app.phone)
        val restored = Store(app)
        assertFalse(key in restored.restore)
        assertEquals(1700000000L, restored.receiverCutoffs[key])
    }
}
