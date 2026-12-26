@file:Suppress("DEPRECATION", "MissingPermission")

package com.dcotz.dogtracking

import android.bluetooth.*
import android.bluetooth.le.*
import android.os.*
import java.util.UUID

/**
 * All state transitions run on the main handler. Ignore late callbacks from closed GATT objects.
 */
class Ble(private val app: Tracker) : BluetoothGattCallback() {
    private val service = UUID.fromString("6ba1b218-15a8-461f-9fa8-5dcae273eafd")
    private val from = UUID.fromString("2c55e69e-4993-11ed-b878-0242ac120002")
    private val to = UUID.fromString("f75c76d2-129e-4dad-a1dd-7866124401e7")
    private val signal = UUID.fromString("ed9da18c-a800-4f66-a670-aa7547e34453")
    private val cccd = UUID.fromString("00002902-0000-1000-8000-00805f9b34fb")
    private val adapter
        get() = app.getSystemService(BluetoothManager::class.java)?.adapter

    private val h = Handler(Looper.getMainLooper())
    val results = linkedMapOf<String, String>()
    private var scan: ScanCallback? = null
    val scanning
        get() = scan != null

    private var gatt: BluetoothGatt? = null
    private var mtu = 23
    private var reading = false
    private var pendingRead = false
    private var writing = false
    private var deadline: Runnable? = null
    private var queued: ByteArray? = null
    private var response: ((Boolean) -> Unit)? = null
    val busy
        get() = response != null

    val open
        get() = gatt != null

    fun stopScan() {
        val old = scan ?: return
        scan = null
        runCatching { adapter?.bluetoothLeScanner?.stopScan(old) }
        app.status =
            if (results.isEmpty()) "No receivers. Check Bluetooth and location settings."
            else "Choose a receiver"
    }

    fun discover() {
        if (open || scanning) return
        results.clear()
        val cb =
            object : ScanCallback() {
                override fun onScanResult(type: Int, result: ScanResult) {
                    if (scan !== this) return
                    results[result.device.address] = result.scanRecord?.deviceName ?: "Meshtastic"
                }

                override fun onScanFailed(code: Int) {
                    if (scan === this) {
                        stopScan()
                        app.status = "Scan failed ($code). Check permissions."
                    }
                }
            }
        scan = cb
        app.status = "Scanning…"
        try {
            val scanner = adapter?.bluetoothLeScanner ?: error("Bluetooth off")
            scanner.startScan(
                listOf(ScanFilter.Builder().setServiceUuid(ParcelUuid(service)).build()),
                ScanSettings.Builder().setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY).build(),
                cb,
            )
            h.postDelayed({ if (scan === cb) stopScan() }, 15000)
        } catch (e: Exception) {
            stopScan()
            app.status = "Enable Bluetooth and grant scan permissions."
        }
    }

    fun connect(address: String, timeout: Long) {
        stopScan()
        try {
            val device = adapter?.getRemoteDevice(address) ?: error("Bluetooth unavailable")
            gatt =
                device.connectGatt(
                    app,
                    false,
                    this,
                    BluetoothDevice.TRANSPORT_LE,
                    BluetoothDevice.PHY_LE_1M_MASK,
                    h,
                )
            check(open)
            limit(timeout, "Link timed out")
        } catch (e: Exception) {
            app.lost("Bluetooth unavailable or permission missing")
        }
    }

    fun limit(seconds: Long = 0, reason: String = "Sync timed out") {
        deadline?.let { h.removeCallbacks(it) }
        deadline = null
        if (seconds > 0)
            deadline = Runnable { app.lost(reason) }.also { h.postDelayed(it, seconds * 1000) }
    }

    fun close() {
        stopScan()
        val old = gatt
        gatt = null
        h.removeCallbacksAndMessages(null)
        runCatching { old?.disconnect() }
        runCatching { old?.close() }
        reading = false
        pendingRead = false
        writing = false
        queued = null
        response = null
        mtu = 23
    }

    private fun operation(block: () -> Boolean) {
        if (!runCatching(block).getOrDefault(false)) app.lost("Bluetooth operation failed")
    }

    override fun onConnectionStateChange(g: BluetoothGatt, status: Int, state: Int) {
        if (g !== gatt) return
        if (status != 0 || state == BluetoothProfile.STATE_DISCONNECTED)
            return app.lost("Link lost ($status)")
        if (state != BluetoothProfile.STATE_CONNECTED) return
        app.status = "Discovering service • accept Android pairing"
        limit(45, "Pairing or setup timed out")
        operation { g.requestMtu(512) }
    }

    override fun onMtuChanged(g: BluetoothGatt, size: Int, status: Int) {
        if (g !== gatt || mtu != 23) return
        if (status != 0 || size < 64) return app.lost("Unsupported Bluetooth packet size")
        mtu = size
        operation { g.discoverServices() }
    }

    override fun onServicesDiscovered(g: BluetoothGatt, status: Int) {
        if (g !== gatt) return
        operation {
            val s = g.getService(service)
            val c = s.getCharacteristic(signal)
            val d = c.getDescriptor(cccd)
            d.value = BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE
            status == 0 &&
                s.getCharacteristic(from) != null &&
                s.getCharacteristic(to) != null &&
                g.setCharacteristicNotification(c, true) &&
                g.writeDescriptor(d)
        }
    }

    override fun onDescriptorWrite(g: BluetoothGatt, d: BluetoothGattDescriptor, status: Int) {
        if (g !== gatt || d.uuid != cccd) return
        if (status != 0) return app.lost("Pairing failed ($status)")
        app.sync()
    }

    // A notification during a read is a second drain request. Serialize it with writes.
    override fun onCharacteristicChanged(g: BluetoothGatt, c: BluetoothGattCharacteristic) {
        if (g === gatt && c.uuid == signal && (app.request != 0L || app.ready)) drain()
    }

    override fun onCharacteristicChanged(
        g: BluetoothGatt,
        c: BluetoothGattCharacteristic,
        value: ByteArray,
    ) {
        onCharacteristicChanged(g, c)
    }

    fun drain() {
        pendingRead = true
        pump()
    }

    fun send(bytes: ByteArray, done: (Boolean) -> Unit) {
        check(!busy)
        if (!open || bytes.size > mtu - 3) {
            done(false)
            return
        }
        queued = bytes
        response = done
        pump()
    }

    private fun pump() {
        val g = gatt ?: return
        if (reading || writing) return
        val data = queued
        if (data != null) {
            writing = true
            queued = null
            val callback = response
            h.postDelayed(
                { if (g === gatt && writing && response === callback) app.lost("Write timed out") },
                15000,
            )
            operation {
                val c = g.getService(service).getCharacteristic(to)
                c.writeType = BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT
                c.value = data
                g.writeCharacteristic(c)
            }
        } else if (
            pendingRead && (app.foreground || app.hike != null || !app.ready || app.request != 0L)
        ) {
            reading = true
            pendingRead = false
            val token = ++readToken
            h.postDelayed(
                { if (g === gatt && reading && token == readToken) app.lost("Read timed out") },
                30000,
            )
            operation { g.readCharacteristic(g.getService(service).getCharacteristic(from)) }
        }
    }

    private var readToken = 0

    override fun onCharacteristicWrite(
        g: BluetoothGatt,
        c: BluetoothGattCharacteristic,
        status: Int,
    ) {
        if (g !== gatt || c.uuid != to || !writing) return
        writing = false
        val done = response
        response = null
        done?.invoke(status == 0)
        pump()
    }

    override fun onCharacteristicRead(
        g: BluetoothGatt,
        c: BluetoothGattCharacteristic,
        status: Int,
    ) {
        finishRead(g, c, c.value, status)
    }

    // API 33 supplies an immutable callback snapshot instead of the mutable characteristic value.
    override fun onCharacteristicRead(
        g: BluetoothGatt,
        c: BluetoothGattCharacteristic,
        value: ByteArray,
        status: Int,
    ) {
        finishRead(g, c, value, status)
    }

    private fun finishRead(
        g: BluetoothGatt,
        c: BluetoothGattCharacteristic,
        data: ByteArray?,
        status: Int,
    ) {
        if (g !== gatt || c.uuid != from || !reading) return
        reading = false
        if (status != 0) return app.lost("Read failed ($status)")
        if (data != null && data.isNotEmpty()) {
            app.frame(data)
            if (g === gatt) pendingRead = true
        } else if (!pendingRead) {
            app.empty()
            if (g === gatt && app.request != 0L)
                h.postDelayed({ if (g === gatt && app.request != 0L) drain() }, 400)
        }
        pump()
    }
}
