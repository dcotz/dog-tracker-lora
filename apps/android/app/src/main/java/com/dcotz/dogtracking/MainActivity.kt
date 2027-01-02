package com.dcotz.dogtracking

import android.Manifest.permission.*
import android.app.*
import android.content.*
import android.graphics.*
import android.net.Uri
import android.os.*
import android.text.*
import android.view.*
import android.widget.*
import kotlin.math.*

const val TEAL = 0xff00685f.toInt()
const val WARN = 0xffad4900.toInt()
const val INK = 0xff162e3e.toInt()
const val OPEN_TAB_ACTION = "com.dcotz.dogtracking.OPEN_TAB"
val palette =
    linkedMapOf(
        "Blue" to "#007AFF",
        "Teal" to "#008781",
        "Green" to "#258535",
        "Orange" to "#e56d00",
        "Pink" to "#db215a",
        "Purple" to "#8639bf",
        "Red" to "#da3029",
    )
val groups = listOf("My dogs", "People", "Base stations")
val kinds = listOf("dog", "person", "base station")

class MainActivity : Activity() {
    val app
        get() = application as Tracker

    val db
        get() = app.store

    val density
        get() = resources.displayMetrics.density

    fun dp(n: Int) = (density * n).roundToInt()

    fun column() = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }

    fun row() = LinearLayout(this).apply { gravity = Gravity.CENTER_VERTICAL }

    fun label(s: String, size: Int = 15, color: Int = INK) =
        TextView(this).apply {
            text = s
            textSize = size.toFloat()
            setTextColor(color)
            setPadding(dp(10), dp(6), dp(10), dp(6))
            if (size >= 18) setTypeface(null, Typeface.BOLD)
        }

    fun button(s: String, enabled: Boolean = true, act: () -> Unit) =
        Button(this).apply {
            text = s
            isAllCaps = false
            isEnabled = enabled
            minimumHeight = dp(48)
            setOnClickListener {
                act()
                refresh()
            }
        }

    fun toggle(s: String, on: Boolean, enabled: Boolean = true, act: (Boolean) -> Unit) =
        Switch(this).apply {
            text = s
            isChecked = on
            isEnabled = enabled
            minHeight = dp(48)
            setPadding(dp(10), 0, dp(10), 0)
            setOnCheckedChangeListener { _, b ->
                act(b)
                refresh()
            }
        }

    fun LinearLayout.flex(v: View) {
        addView(v, LinearLayout.LayoutParams(0, -2, 1f))
    }

    fun LinearLayout.fill(v: View) {
        addView(v, LinearLayout.LayoutParams(-1, 0, 1f))
    }

    fun LinearLayout.section(s: String) {
        addView(label(s, 19, TEAL).apply { setBackgroundColor(0xffe5f2ef.toInt()) })
    }

    fun ask(title: String, s: String, action: String = "Confirm", act: () -> Unit) {
        AlertDialog.Builder(this)
            .setTitle(title)
            .setMessage(s)
            .setNegativeButton("Cancel", null)
            .setPositiveButton(action) { _, _ ->
                act()
                refresh()
            }
            .show()
    }

    fun toast(s: String) = Toast.makeText(this, s, Toast.LENGTH_LONG).show()

    private lateinit var body: FrameLayout
    private lateinit var error: TextView
    private val buttons = mutableListOf<Button>()
    var tab = 0
    var chat: Channel? = null
    private var route: String? = null
    var render: () -> Unit = {}
    var refreshDialog: (() -> Unit)? = null
    private val handler = Handler(Looper.getMainLooper())
    private var ticks = 0
    private val tick =
        object : Runnable {
            override fun run() {
                app.tick()
                if (ticks++ % 5 == 0) app.offer()
                refresh()
                handler.postDelayed(this, 1000)
            }
        }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val root = column()
        root.setBackgroundColor(Color.WHITE)
        root.setOnApplyWindowInsetsListener { view, w ->
            @Suppress("DEPRECATION")
            view.setPadding(
                w.systemWindowInsetLeft,
                w.systemWindowInsetTop,
                w.systemWindowInsetRight,
                w.systemWindowInsetBottom,
            )
            w
        }
        error = label("", 14, WARN)
        body = FrameLayout(this)
        root.addView(error)
        root.fill(body)
        val nav = row()
        for ((i, name) in
            listOf("🗺\nMap", "➤\nCompass", "🐾\nTracking", "☷\nStatus", "💬\nMessages")
                .withIndex()) {
            val b = button(name) { show(i) }
            b.textSize = 11f
            b.minWidth = 0
            b.setPadding(0, dp(6), 0, dp(6))
            buttons.add(b)
            nav.flex(b)
        }
        root.addView(nav)
        setContentView(root)
        show(savedInstanceState?.getInt("tab") ?: 0)
        if (savedInstanceState == null) deliver(intent)
    }

    override fun onSaveInstanceState(out: Bundle) {
        super.onSaveInstanceState(out)
        out.putInt("tab", tab)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        deliver(intent)
    }

    private fun deliver(i: Intent) {
        val key = i.action ?: return
        if (key == OPEN_TAB_ACTION) {
            val index =
                listOf("map", "compass", "tracking", "status", "messages")
                    .indexOf(i.getStringExtra("tab")?.trim()?.lowercase())
            if (index >= 0) show(index) else toast("Unknown tab.")
        } else if (key == "tracking") show(2)
        else if (key.contains("/") && i.component?.className == javaClass.name) {
            show(4)
            route = key
        }
    }

    private var interacting = false

    override fun dispatchTouchEvent(event: MotionEvent): Boolean {
        interacting =
            event.actionMasked != MotionEvent.ACTION_UP &&
                event.actionMasked != MotionEvent.ACTION_CANCEL
        return super.dispatchTouchEvent(event)
    }

    override fun onStart() {
        super.onStart()
        app.foreground = true
        app.currentActivity = java.lang.ref.WeakReference(this)
        app.sensors.update()
        if (app.ready) app.ble.drain()
        if (db.error.isNotBlank()) db.save()
        handler.post(tick)
    }

    override fun onStop() {
        handler.removeCallbacksAndMessages(null)
        app.foreground = false
        app.ble.stopScan()
        app.sensors.update()
        super.onStop()
    }

    override fun onRequestPermissionsResult(code: Int, p: Array<out String>, r: IntArray) {
        super.onRequestPermissionsResult(code, p, r)
        if (code == 1 && r.isNotEmpty() && r.all { it == 0 }) scan()
        else if (r.any { it != 0 })
            toast("Permission denied. Check Android Settings → Apps → Dog Tracking.")
        app.sensors.update()
    }

    fun location() {
        if (!app.allowed(ACCESS_FINE_LOCATION))
            requestPermissions(arrayOf(ACCESS_COARSE_LOCATION, ACCESS_FINE_LOCATION), 2)
    }

    fun scan() {
        app.auto = false
        val needed =
            if (Build.VERSION.SDK_INT >= 31) arrayOf(BLUETOOTH_SCAN, BLUETOOTH_CONNECT)
            else arrayOf(ACCESS_FINE_LOCATION)
        if (needed.all { app.allowed(it) }) app.ble.discover() else requestPermissions(needed, 1)
    }

    override fun onBackPressed() {
        if (chat != null) show(4) else if (tab != 0) show(0) else super.onBackPressed()
    }

    fun show(index: Int, c: Channel? = null) {
        route = null
        tab = index
        chat = c
        app.sensors.tab = index
        app.sensors.update()
        body.removeAllViews()
        render = {}
        body.addView(
            when (index) {
                0 -> mapPage()
                1 -> compass()
                2 -> tracking()
                3 -> statusPage()
                else -> messages(c)
            }
        )
        buttons.forEachIndexed { i, b ->
            b.setBackgroundColor(if (index == i) 0xffbcece3.toInt() else 0xfff4f7f8.toInt())
        }
        refresh()
    }

    fun refresh() {
        if (!::body.isInitialized) return
        if (app.ready && route != null) {
            val matching = app.channels.values.find { it.key == route }
            route = null
            show(4, matching)
            return
        }
        error.text = db.error
        error.visibility = if (db.error.isBlank()) View.GONE else View.VISIBLE
        val unread = app.channels.values.sumOf { c -> db.history(c.key).count { it.unread } }
        buttons[4].text = "💬" + (if (unread > 0) " $unread" else "") + "\nMessages"
        render()
        refreshDialog?.invoke()
    }

    fun page(header: LinearLayout? = null, draw: LinearLayout.() -> Unit): View {
        val root = column()
        if (header != null) root.addView(header)
        val list = column()
        val scroll = ScrollView(this)
        scroll.addView(list)
        root.fill(scroll)
        render = {
            if (!interacting && !scroll.isPressed) {
                val y = scroll.scrollY
                list.removeAllViews()
                list.draw()
                scroll.post { scroll.scrollTo(0, y) }
            }
        }
        return root
    }

    private fun mapPage(): View {
        val panel = FrameLayout(this)
        val map = FieldMap(this, app).apply { tag = "field-map" }
        val maps = app.maps
        fun overlay(view: View, gravity: Int, w: Int = -2, h: Int = -2) {
            panel.addView(
                view,
                FrameLayout.LayoutParams(w, h, gravity).apply {
                    setMargins(dp(8), dp(6), dp(8), dp(6))
                },
            )
        }
        panel.addView(map)
        val badge =
            label("", 13, Color.WHITE).apply {
                maxWidth = dp(255)
                setBackgroundColor(0xe5233944.toInt())
            }
        overlay(badge, Gravity.TOP or Gravity.START)
        val controls = column()
        val style =
            button("🗺") {
                when {
                    maps.offline -> maps.use(false)
                    maps.hybrid -> maps.hybrid = false
                    maps.key.isNotEmpty() -> maps.hybrid = true
                    else -> keyDialog()
                }
                map.invalidate()
            }
        style.setOnLongClickListener {
            keyDialog()
            true
        }
        val fit = button("⛶") { map.fit() }.apply { contentDescription = "Fit map" }
        for (b in listOf(style, fit)) {
            b.setPadding(0, 0, 0, 0)
            b.textSize = 21f
            b.background =
                android.graphics.drawable.GradientDrawable().apply {
                    shape = android.graphics.drawable.GradientDrawable.OVAL
                    setColor(Color.WHITE)
                }
            b.elevation = dp(4).toFloat()
            controls.addView(
                b,
                LinearLayout.LayoutParams(dp(48), dp(48)).apply { bottomMargin = dp(6) },
            )
        }
        overlay(controls, Gravity.TOP or Gravity.END)
        val download = button("↓") { areaDialog(map) }.apply { contentDescription = "Offline area" }
        overlay(download, Gravity.BOTTOM or Gravity.START, dp(54), dp(52))
        val credit = column()
        val logo =
            ImageView(this).apply {
                setImageResource(R.drawable.maptiler)
                contentDescription = "MapTiler"
                setOnClickListener { browse("https://www.maptiler.com/") }
            }
        credit.addView(logo, dp(80), dp(24))
        val attribution =
            label("", 11).apply {
                setBackgroundColor(0xeeffffff.toInt())
                setOnClickListener { browse("https://www.openstreetmap.org/copyright") }
            }
        credit.addView(attribution)
        overlay(credit, Gravity.END or Gravity.BOTTOM)
        render = {
            val visible = db.profiles.filter { it.visible && it.number != app.local }
            val empty =
                when {
                    db.profiles.isEmpty() -> "Add a profile in Tracking"
                    visible.isEmpty() -> "All profiles hidden • Show in Status"
                    visible.none { it.point != null } -> "Waiting for positions"
                    else -> ""
                }
            val state =
                if (app.ready) "connected" else if (app.ble.open) "connecting…" else "offline"
            badge.text =
                listOf(
                        "Handheld $state · ${app.source}",
                        app.gpsWarning,
                        if (app.hike != null) app.healthLabel else "",
                        empty,
                        maps.progress,
                        if (!maps.offline) maps.issue else "",
                    )
                    .filter { it.isNotBlank() }
                    .joinToString("\n")
            fit.isEnabled = app.origin != null || visible.any { it.point != null }
            style.text = if (maps.offline) "↗" else if (maps.hybrid) "🌍" else "🗺"
            style.contentDescription =
                if (maps.offline) "Return online" else if (maps.hybrid) "Hybrid" else "Standard"
            download.text = if (maps.offline) "✓" else "↓"
            val hybrid = maps.hybrid && !maps.offline
            logo.visibility = if (hybrid) View.VISIBLE else View.GONE
            attribution.text =
                (if (hybrid) "© MapTiler · " else "") + "© OpenStreetMap contributors"
            map.refresh()
        }
        return panel
    }

    fun browse(url: String) {
        runCatching { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url))) }
            .onFailure { toast(url) }
    }

    private fun keyDialog() {
        val key =
            EditText(this).apply {
                hint = "Personal MapTiler key"
                inputType = 129
            }
        AlertDialog.Builder(this)
            .setTitle("Hybrid • online only")
            .setMessage(
                "Optional MapTiler imagery uses your plan quota. The key stays in memory until the app exits."
            )
            .setView(key)
            .setNeutralButton("Get key") { _, _ ->
                browse("https://cloud.maptiler.com/account/keys/")
            }
            .setNegativeButton("Cancel", null)
            .setPositiveButton("Use Hybrid") { _, _ ->
                val k = key.text.toString().trim()
                if (k.matches(Regex("[A-Za-z0-9_-]+"))) {
                    app.maps.key = k
                    app.maps.hybrid = true
                    refresh()
                }
            }
            .show()
    }

    private fun areaDialog(map: FieldMap) {
        val m = app.maps
        val b = map.bounds()
        val content = column()
        val dialog =
            AlertDialog.Builder(this)
                .setTitle("Offline map")
                .setView(content)
                .setNegativeButton("Close", null)
                .create()
        content.addView(
            label(
                "%.2f × %.2f km • maximum 8 × 8 km\nBounds are sent to Overpass. Trails may be incomplete. No automatic updates."
                    .format(b.width / 1000, b.height / 1000)
            )
        )
        content.addView(
            button("Download visible area", b.valid && !m.busy) {
                dialog.dismiss()
                if (m.area != null || m.progress.contains("unreadable"))
                    ask(
                        "Replace area?",
                        "Keep the previous map until the new one succeeds.",
                        "Replace",
                    ) {
                        m.download(b)
                    }
                else m.download(b)
            }
        )
        if (m.area != null) {
            content.addView(
                button(if (m.offline) "Show saved area" else "Use offline map") {
                    m.use(true)
                    dialog.dismiss()
                }
            )
            content.addView(
                button("Delete saved area", !m.busy) {
                    dialog.dismiss()
                    ask(
                        "Delete offline map?",
                        "Internet will be needed to download it again.",
                        "Delete",
                    ) {
                        m.remove()
                    }
                }
            )
        }
        dialog.show()
    }
}
