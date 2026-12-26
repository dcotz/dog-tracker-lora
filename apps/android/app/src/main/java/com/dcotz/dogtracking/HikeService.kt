package com.dcotz.dogtracking

import android.Manifest.permission.POST_NOTIFICATIONS
import android.app.*
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.*

class Alerts(private val app: Tracker) {
    private val nm = app.getSystemService(NotificationManager::class.java)

    init {
        for ((key, label) in
            listOf(
                "walk" to "Hiking session",
                "chat" to "Hiking messages",
                "loss" to "Receiver interruption",
            )) {
            nm.createNotificationChannel(
                NotificationChannel(
                        key,
                        label,
                        if (key == "walk") NotificationManager.IMPORTANCE_LOW
                        else NotificationManager.IMPORTANCE_DEFAULT,
                    )
                    .apply { setShowBadge(false) }
            )
        }
    }

    fun link(key: String = "") =
        PendingIntent.getActivity(
            app,
            0,
            Intent(app, MainActivity::class.java)
                .setAction(key)
                .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )

    private fun alert(group: String, key: String, title: String, body: String): String {
        if (!app.store.alerts) return "Alerts off"
        if (
            !nm.areNotificationsEnabled() ||
                nm.getNotificationChannel(group).importance == 0 ||
                (Build.VERSION.SDK_INT >= 33 && !app.allowed(POST_NOTIFICATIONS))
        )
            return "Notifications blocked"
        return try {
            nm.notify(
                key,
                2,
                Notification.Builder(app, group)
                    .setContentTitle(title)
                    .setContentText(body)
                    .setSmallIcon(android.R.drawable.ic_dialog_info)
                    .setContentIntent(link(key))
                    .setVisibility(Notification.VISIBILITY_PRIVATE)
                    .setAutoCancel(true)
                    .build(),
            )
            "Submitted to Android"
        } catch (e: Exception) {
            "Notification unavailable"
        }
    }

    fun message(c: Channel, sender: String, body: String) =
        alert("chat", c.key, "$sender · ${c.name}", body.take(90))

    fun outage() {
        alert("loss", "tracking", "Check hiking connection", "Check the handheld and GPS feed.")
    }

    fun clear(key: String) {
        nm.cancel(key, 2)
    }

    fun clearAll() {
        nm.activeNotifications
            .filter { it.notification.channelId == "chat" }
            .forEach { nm.cancel(it.tag, it.id) }
    }
}

/** A visible user-started session only. Never resurrect consent on process restart. */
class HikeService : Service() {
    override fun onBind(intent: Intent?) = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val app = application as Tracker
        if (intent?.action == "stop" || app.hike == null) {
            app.stop()
            stopSelf()
            return START_NOT_STICKY
        }
        val stop =
            PendingIntent.getService(
                this,
                1,
                Intent(this, HikeService::class.java).setAction("stop"),
                PendingIntent.FLAG_IMMUTABLE,
            )
        val note =
            Notification.Builder(this, "walk")
                .setSmallIcon(android.R.drawable.ic_menu_compass)
                .setOngoing(true)
                .setContentTitle("Dog Tracking • Hiking Mode")
                .setContentText(app.source + " GPS • Tap to check connection")
                .setContentIntent(app.alerts.link("tracking"))
                .addAction(Notification.Action.Builder(null, "Stop", stop).build())
                .build()
        try {
            if (Build.VERSION.SDK_INT >= 29)
                startForeground(
                    1,
                    note,
                    ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE or
                        (if (app.phone) ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION else 0),
                )
            else startForeground(1, note)
            handler.post(check)
        } catch (e: Exception) {
            app.stop("Service permission missing")
            stopSelf()
        }
        return START_NOT_STICKY
    }

    private val handler = Handler(Looper.getMainLooper())
    // Permission watchdog only. BLE notifications and GPS callbacks drive data.
    private val check =
        object : Runnable {
            override fun run() {
                val app = application as Tracker
                if (app.hike == null) return
                app.tick()
                handler.postDelayed(this, 10000)
            }
        }

    override fun onDestroy() {
        handler.removeCallbacksAndMessages(null)
        (application as Tracker).stop("Service stopped")
        super.onDestroy()
    }
}
