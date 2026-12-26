package com.dcotz.dogtracking

import android.Manifest.permission.ACCESS_FINE_LOCATION
import android.app.AlertDialog
import android.graphics.*
import android.view.*
import android.widget.*

fun MainActivity.compass(): View {
    val stack = column()
    val target =
        button("Select a profile") {
            val items = db.profiles.filter { it.number != app.local }
            AlertDialog.Builder(this)
                .setTitle("Select a profile")
                .setItems(
                    items.map { "${symbols[it.kind]} ${app.name(it.number)}" }.toTypedArray()
                ) { _, i ->
                    db.selected = items[i].number
                    db.save()
                    refresh()
                }
                .show()
        }
    val warning = label("", 15, WARN)
    val distance = label("", 32).apply { gravity = Gravity.CENTER }
    val details = label("")
    val dial =
        object : View(this) {
            val paint = Paint(Paint.ANTI_ALIAS_FLAG)

            override fun onDraw(c: Canvas) {
                val r = minOf(width, height) * 0.44f
                c.translate(width / 2f, height / 2f)
                paint.style = Paint.Style.STROKE
                paint.strokeWidth = 3 * density
                paint.color = INK
                c.drawCircle(0f, 0f, r, paint)
                for (i in 0..35) {
                    c.drawLine(
                        0f,
                        -r,
                        0f,
                        -r * (if (i == 0) 0.75f else if (i % 9 == 0) 0.85f else 0.94f),
                        paint,
                    )
                    c.rotate(10f)
                }
                val p = app.selected ?: return
                val bearing = app.origin?.bearing(p.point ?: return) ?: return
                val heading = app.sensors.heading(true) ?: return
                c.rotate((bearing - heading).toFloat())
                paint.style = Paint.Style.FILL
                paint.color = p.color
                c.drawPath(
                    Path().apply {
                        moveTo(0f, -r * 0.72f)
                        lineTo(r * .35f, r * .5f)
                        lineTo(0f, r * .26f)
                        lineTo(-r * .35f, r * .5f)
                        close()
                    },
                    paint,
                )
            }
        }
    stack.addView(target)
    stack.addView(warning)
    stack.addView(distance)
    stack.addView(dial, -1, dp(235))
    stack.addView(details)
    stack.addView(
        label("Hold the phone flat and turn until the arrow points up. Check both fix ages.")
    )
    val allow = button("Allow location for true north") { location() }
    stack.addView(allow)
    render = {
        allow.visibility = if (app.allowed(ACCESS_FINE_LOCATION)) View.GONE else View.VISIBLE
        val p = app.selected
        target.text =
            p?.let { "${symbols[it.kind]} ${app.name(it.number)} ▾" } ?: "Select a profile ▾"
        target.setTextColor(p?.color ?: TEAL)
        target.isEnabled = db.profiles.any { it.number != app.local }
        val a = app.origin
        val b = p?.point
        val bearing = if (a != null && b != null) a.bearing(b) else null
        distance.text = if (a != null && b != null) distanceLabel(a.distance(b)) else "—"
        val warnings = mutableListOf<String>()
        if (p == null) warnings.add("Select a profile in Tracking")
        else
            warnings.add(
                "Target • " +
                    (b?.let { age(it.time.rx) } ?: "Never received") +
                    " " +
                    p.warning(app)
            )
        if (a == null || a.time.warning().isNotEmpty()) warnings.add("Origin • ${app.gpsWarning}")
        if (a != null && b != null && bearing == null) warnings.add("At the same point")
        if (app.sensors.heading(true) == null)
            warnings.add("True heading unavailable or unreliable")
        warning.text = warnings.joinToString("\n")
        val compass =
            bearing?.let {
                listOf("N", "NE", "E", "SE", "S", "SW", "W", "NW")[((it + 22.5) / 45).toInt() % 8] +
                    " %.1f° true".format(it)
            } ?: "Bearing unavailable"
        details.text =
            compass +
                " • Height " +
                (if (a != null && b != null) a.height(b) else "Unavailable") +
                "\n${app.source} • ${app.gpsWarning}"
        dial.invalidate()
    }
    return ScrollView(this).apply { addView(stack) }
}
