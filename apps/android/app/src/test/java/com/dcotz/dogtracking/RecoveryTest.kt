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
    fun retryRequiresOriginalSessionAndSnapshot() {
        val pending = Recovery(address, radio, FIRMWARE, 1L, false)
        assertTrue(pending.ownsRetry(7, 7, pending, true))
        assertFalse(pending.ownsRetry(7, 8, pending, true))
        assertFalse(pending.ownsRetry(7, 7, pending.copy(), true))
        assertFalse(pending.ownsRetry(7, 7, null, true))
        assertFalse(pending.ownsRetry(7, 7, pending, false))
    }

    @Test
    fun recoveryRequiresKnownFirmwareModeAndUnchangedSource() {
        val pending = Recovery(address, radio, FIRMWARE, 0L, true)
        assertTrue(pending.accepts(address, radio, FIRMWARE, 0L, true))
        assertFalse(pending.accepts(address, radio, FIRMWARE, 0L, false))
        assertFalse(pending.accepts(address, radio, "different", 0L, true))
        assertFalse(pending.copy(firmware = " ").accepts(address, radio, " ", 0L, true))
        assertFalse(pending.copy(mode = null).accepts(address, radio, FIRMWARE, null, true))
    }

    @Test
    fun changedAddressWithSameMeshIdEndsRecovery() {
        app.hike = 123L
        app.lost("Signal lost")
        app.address = "02:00:00:00:00:02"
        handshake()
        assertFalse(app.ready)
        assertNull(app.hike)
        assertNull(app.recovery)
        assertTrue(app.status.contains("changed"))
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
        // The tracker is ready but the synthetic GATT link is closed.
        // Exercise the real write rejection without starting Bluetooth.
        val channel = Channel(1, "Example", "synthetic/1")
        app.channels[1] = channel
        app.send(channel, "   ")
        assertTrue(app.store.history(channel.key).isEmpty())
        app.send(channel, "Demo")
        assertEquals("Text write failed • Delivery unconfirmed",
            Store(app).history(channel.key).single().state)
        assertNull(app.draftLine)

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

    // Only the simulated application's private directory is involved. A regular
    // file at the directory path makes AtomicFile.startWrite fail even as root.
    private fun withoutWritableStore(action: () -> Unit) {
        val dir = app.noBackupFilesDir
        val saved = dir.resolveSibling("saved-snapshot")
        val blocker = dir.resolveSibling("write-blocker")
        val original = dir.resolve("state.json").readBytes()
        check(dir.renameTo(saved))
        try {
            check(dir.createNewFile())
            action()
        } finally {
            if (dir.isFile) check(dir.renameTo(blocker))
            check(saved.renameTo(dir))
        }
        assertArrayEquals(original, dir.resolve("state.json").readBytes())
    }

    private fun verifyFailedChange(wasPhone: Boolean, reset: Boolean = false) {
        val key = app.identity
        val mode = if (wasPhone) 0L else 1L
        val remote = 0x20000001L
        assertTrue(app.store.commitSettings {
            profiles.add(Profile(remote, "Demo", 0, 0))
            address = this@RecoveryTest.address
            if (wasPhone) {
                consent.add(key)
                restore.add(key)
            }
        })
        app.lost("Disconnected", false)
        handshake(mode = mode)
        assertTrue(app.usable && app.supported)
        assertEquals(wasPhone, app.phone)
        assertFalse(app.gpsPaused)
        val session = app.session
        withoutWritableStore {
            if (reset) {
                app.reset()
                assertFalse(app.ready)
                assertTrue(app.status.contains("Reset failed"))
            } else {
                // Both modes require a GPS command here. With no open GATT,
                // sending would synchronously call lost() and advance the session.
                assertFalse(app.ble.open)
                assertFalse(app.choose(!wasPhone))
                assertEquals(session, app.session)
                assertTrue(app.ready)
                assertTrue(app.gpsPaused)
            }
            assertFalse(app.phone)
            assertTrue(app.store.error.isNotEmpty())
        }

        if (app.ready) app.lost("Disconnected", false)
        handshake(mode = mode)
        assertTrue(app.ready)
        assertTrue(app.gpsPaused)
        assertFalse(app.phone)
        assertNull(app.origin)

        // A later telemetry write must persist the new reading, never the rejected edit.
        val telemetry = Wire.msg(2, Wire.num(1, 42))
        val data = Wire.num(1, 67) + Wire.msg(2, telemetry)
        app.frame(Wire.msg(2, Wire.fixed(1, remote) + Wire.msg(4, data)))
        val reopened = Store(app)
        assertEquals(42L, reopened.profiles.single().battery?.level)
        assertEquals(address, reopened.address)
        assertEquals(wasPhone, key in reopened.consent)
        assertEquals(wasPhone, key in reopened.restore)
        assertFalse(key in reopened.receiverCutoffs)
        assertTrue(app.gpsPaused)

        // Explicitly reconfirm the existing mode. This requires no hardware write.
        assertTrue(app.choose(wasPhone))
        assertFalse(app.gpsPaused)
        assertEquals(wasPhone, app.phone)
    }

    @Test
    fun failedPhoneConsentDoesNotEnableSharing() = verifyFailedChange(wasPhone = false)

    @Test
    fun failedRevocationPausesSharingAcrossReconnect() = verifyFailedChange(wasPhone = true)

    @Test
    fun failedReceiverResetKeepsConsentPaused() = verifyFailedChange(wasPhone = true, reset = true)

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
