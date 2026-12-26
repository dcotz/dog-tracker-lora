package com.dcotz.dogtracking

import android.Manifest.permission.ACCESS_FINE_LOCATION
import android.hardware.*
import android.location.*
import android.os.*
import android.view.WindowManager
import kotlin.math.*

/** One GPS listener for navigation and sharing. Heading never enables position sharing. */
@Suppress("DEPRECATION", "MissingPermission")
class Sensors(private val app: Tracker) : LocationListener, SensorEventListener {
    private val location = app.getSystemService(LocationManager::class.java)
    private val manager = app.getSystemService(SensorManager::class.java)
    private val rotation = manager.getDefaultSensor(Sensor.TYPE_ROTATION_VECTOR)
    private var active = false
    private var listening = false
    var tab = 0
    var point: Point? = null
    private var magnetic: Double? = null
    private var error = 360.0
    private var measured = 0L
    val detail
        get() =
            when {
                !app.allowed(ACCESS_FINE_LOCATION) -> "Allow precise location"
                point?.fresh() != true -> "Waiting for a fresh phone fix"
                else -> "±${point?.accuracy?.roundToInt()} m • ${age(point?.time?.source)}"
            }

    fun update() {
        val permitted = app.allowed(ACCESS_FINE_LOCATION)
        val need =
            permitted &&
                ((app.foreground && tab == 1) ||
                    (app.phone && (app.foreground || app.hike != null)))
        if (active != need) {
            if (need) {
                try {
                    location.requestLocationUpdates(LocationManager.GPS_PROVIDER, 2000, 0f, this)
                    active = true
                } catch (e: Exception) {
                    app.gpsStatus = "GPS unavailable"
                }
            } else {
                location.removeUpdates(this)
                active = false
                point = null
            }
        }
        val orient = app.foreground && (tab == 1 || (tab == 0 && app.phone))
        if (orient != listening) {
            if (orient && rotation != null)
                manager.registerListener(this, rotation, SensorManager.SENSOR_DELAY_UI)
            else manager.unregisterListener(this)
            listening = orient
            magnetic = null
        }
    }

    override fun onLocationChanged(l: Location) {
        if (!active || !l.hasAccuracy() || !l.accuracy.isFinite() || l.accuracy < 0) return
        val hae =
            l.altitude.takeIf {
                l.hasAltitude() &&
                    l.hasVerticalAccuracy() &&
                    l.verticalAccuracyMeters.isFinite() &&
                    l.verticalAccuracyMeters >= 0 &&
                    it.isFinite()
            }
        val msl =
            if (
                Build.VERSION.SDK_INT >= 34 &&
                    l.hasMslAltitude() &&
                    l.hasMslAltitudeAccuracy() &&
                    l.mslAltitudeAccuracyMeters >= 0
            )
                l.mslAltitudeMeters
            else null
        val p = Point(l.latitude, l.longitude, Clock(source = l.time / 1000), msl, hae, l.accuracy)
        if (
            !p.fresh() ||
                SystemClock.elapsedRealtimeNanos() - l.elapsedRealtimeNanos !in 0..29999999999L
        )
            return
        point = p
        if (app.hike != null) app.offer()
    }

    override fun onProviderDisabled(provider: String) {
        point = null
    }

    override fun onProviderEnabled(provider: String) {}

    override fun onStatusChanged(provider: String?, status: Int, extras: Bundle?) {}

    override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) {
        if (accuracy <= 0) magnetic = null
    }

    override fun onSensorChanged(e: SensorEvent) {
        if (!listening || e.accuracy <= 0) {
            magnetic = null
            return
        }
        val m = FloatArray(9)
        SensorManager.getRotationMatrixFromVector(m, e.values)
        val display = app.getSystemService(WindowManager::class.java).defaultDisplay.rotation
        val axes = intArrayOf(1, 2, 129, 130)
        SensorManager.remapCoordinateSystem(m, axes[display], axes[(display + 1) % 4], m)
        magnetic = Math.toDegrees(SensorManager.getOrientation(m, FloatArray(3))[0].toDouble())
        measured = e.timestamp
        error = Math.toDegrees(e.values.getOrNull(4)?.toDouble() ?: -1.0)
    }

    fun heading(strict: Boolean): Double? {
        val h =
            magnetic?.takeIf {
                it.isFinite() && SystemClock.elapsedRealtimeNanos() - measured in 0..9999999999L
            } ?: return null
        if (strict && error !in 0.0..30.0) return null
        val p = point?.takeIf { it.fresh() } ?: return if (strict) null else h
        return (h +
            GeomagneticField(
                    p.lat.toFloat(),
                    p.lon.toFloat(),
                    (p.hae ?: 0.0).toFloat(),
                    System.currentTimeMillis(),
                )
                .declination +
            360) % 360
    }
}
