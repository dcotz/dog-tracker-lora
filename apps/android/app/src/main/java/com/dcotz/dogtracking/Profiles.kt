package com.dcotz.dogtracking

import android.Manifest.permission.*
import android.app.AlertDialog
import android.graphics.*
import android.os.Build
import android.text.*
import android.view.*
import android.widget.*
import kotlin.math.*

fun EditText.watch(action: () -> Unit) {
    addTextChangedListener(
        object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}

            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {}

            override fun afterTextChanged(s: Editable?) = action()
        }
    )
}

fun MainActivity.tracking() = page {
    section("Hiking Mode")
    val h = app.hike
    addView(
        label(
            app.healthLabel + (h?.let { " · ${elapsed(now()-it)}" } ?: ""),
            17,
            if (h != null && app.healthLabel != "Hiking active") WARN else TEAL,
        )
    )
    if (h != null) addView(button("Stop Hiking Mode") { app.stop() })
    else
        addView(
            button("Start Hiking Mode", app.usable && !app.gpsPaused && (!app.phone || app.origin != null)) {
                app.start()
            }
        )
    addView(label("${app.source} • ${app.gpsWarning}"))
    if (app.phone)
        addView(
            label(
                "Last automatic Bluetooth write • " +
                    (app.lastWrite?.let { age(it) } ?: "waiting for first write")
            )
        )
    addView(
        toggle("Hiking message alerts", db.alerts) {
            if (!db.commitSettings { alerts = it }) return@toggle
            if (it && Build.VERSION.SDK_INT >= 33 && !app.allowed(POST_NOTIFICATIONS))
                requestPermissions(arrayOf(POST_NOTIFICATIONS), 3)
            if (!it) app.alerts.clearAll()
        }
    )
    if (!app.bluetooth() && app.ready) addView(label("Bluetooth permission missing", 14, WARN))
    if (
        db.alerts &&
            !getSystemService(android.app.NotificationManager::class.java).areNotificationsEnabled()
    )
        addView(label("Allow notifications in Android Settings.", 14, WARN))
    if (app.lastText.isNotEmpty()) addView(label("Last hiking text • ${app.lastText}"))
    addView(
        button("Connection history") {
            ask("On this device", db.events.joinToString("\n").ifEmpty { "No events" }, "Clear") {
                db.events.clear()
                db.save()
            }
        }
    )
    section("Handheld receiver")
    addView(label(app.status + (if (app.request != 0L) " • ${app.count} records" else ""), 16))
    if (app.gpsStatus.isNotBlank()) addView(label(app.gpsStatus, 14, WARN))
    if (app.ready) {
        addView(label("${app.receiverName} · ${id(app.local)}\n${app.firmware}"))
        addView(
            row().apply {
                for (phone in listOf(false, true)) flex(
                    button(
                        (if (phone) "Phone" else "Receiver") +
                            " GPS" +
                            if (!app.gpsPaused && phone == app.phone) " ✓" else "",
                        app.usable && app.supported && h == null && (app.gpsPaused || app.phone != phone),
                    ) {
                        gps(phone)
                    }
                )
            }
        )
        if (!app.supported)
            addView(label("GPS changes require non-fixed, verified $FIRMWARE settings.", 14, WARN))
        if (app.identity in db.restore)
            addView(
                button("Restore onboard GPS", h == null && app.usable && app.supported) {
                    gps(false)
                }
            )
        addView(button("Download node database", h == null && app.usable) { app.sync(true) })
    }
    if (app.recovery != null && !app.ble.open)
        addView(label("Waiting for the same receiver. Stop Hiking Mode to cancel."))
    if (app.ble.open)
        addView(
            button(if (app.ready) "Disconnect" else "Cancel") {
                app.lost("Disconnected", false)
                app.sensors.update()
            }
        )
    else if (app.recovery == null) {
        addView(toggle("Fast connection", app.fast, !app.ble.scanning) { app.fast = it })
        if (!app.bluetooth()) addView(label("Allow Nearby devices when scanning.", 14, WARN))
        if (Build.VERSION.SDK_INT < 31)
            addView(
                label(
                    "Android 8–11 requires location access and Location enabled for BLE scans.",
                    13,
                )
            )
        addView(
            row().apply {
                flex(
                    button(if (app.ble.scanning) "Stop scan" else "Scan for receivers") {
                        if (app.ble.scanning) app.ble.stopScan() else scan()
                    }
                )
                flex(
                    button("Retry", db.address.isNotBlank() && app.bluetooth()) {
                        app.connect(db.address, true)
                    }
                )
            }
        )
        for ((address, name) in app.ble.results) addView(
            button("$name · ${address.takeLast(8)}") { app.connect(address) }
        )
    }
    addView(
        button("Reset receivers…", h == null) {
            ask(
                "Forget receiver?",
                "Clears connection and phone consent. Onboard GPS may remain disabled. Profiles, chats and restoration records stay here.",
                "Reset",
            ) {
                app.reset()
            }
        }
    )
    if (!app.allowed(ACCESS_FINE_LOCATION)) addView(button("Allow precise location") { location() })
    for ((i, title) in groups.withIndex()) {
        section(title)
        for (p in db.profiles.filter { it.kind == i }) {
            addView(
                row().apply {
                    flex(
                        button(
                                "${symbols[i]} ${p.name} " +
                                    (if (db.selected == p.number) "✓" else "") +
                                    "\n${id(p.number)}",
                                app.local != p.number,
                            ) {
                                db.commitSettings { selected = p.number }
                            }
                            .apply { setTextColor(p.color) }
                    )
                    addView(button("Edit") { profileDialog(i, p) })
                }
            )
        }
        addView(button("Add ${kinds[i]}") { profileDialog(i, null) })
    }
}

private fun MainActivity.gps(phone: Boolean) {
    val token = app.session
    val note =
        if (phone)
            "The handheld may broadcast your precise phone location on mesh channels and resume on reconnect. Enabled onboard GPS will be disabled. Disconnect or uninstall may leave it disabled."
        else
            "Stop the phone feed and restore GPS only if disabled by this app. Wait for an onboard fix."
    ask("Change GPS source?", note + " The handheld may reboot. Use Retry to verify it.") {
        if (token == app.session) {
            if (app.choose(phone) && phone) location()
        }
    }
}

internal fun Store.profileConflict(number: Long, original: Profile?) =
    profiles.any { it !== original && it.number == number }

internal fun Store.saveProfile(value: Profile, original: Profile?, select: Boolean = true) =
    commitSettings {
        if (original == null) profiles.add(value) else profiles[profiles.indexOf(original)] = value
        if (select) selected = value.number
    }

internal fun Store.deleteProfile(profile: Profile) = commitSettings {
    profiles.remove(profile)
    if (selected == profile.number) selected = 0
}

private fun MainActivity.profileDialog(kind: Int, p: Profile?) {
    val box = column()
    val name =
        EditText(this).apply {
            hint = "Local name"
            setText(p?.name.orEmpty())
        }
    val number =
        EditText(this).apply {
            hint = "!1234abcd"
            setText(p?.let { id(it.number) }.orEmpty())
        }
    val sender =
        button("Choose a position sender") {
            val ids = app.senders.toList()
            AlertDialog.Builder(this)
                .setItems(ids.map { "${app.names[it]?:"Unknown"} - ${id(it)}" }.toTypedArray()) {
                    _,
                    i ->
                    number.setText(id(ids[i]))
                }
                .show()
        }
    val color = Spinner(this)
    color.adapter =
        object :
            ArrayAdapter<String>(
                this,
                android.R.layout.simple_spinner_item,
                palette.keys.toList(),
            ) {
            fun swatch(i: Int) =
                label("●  ${getItem(i)}", 18, Color.parseColor(palette.values.elementAt(i))).apply {
                    minHeight = dp(48)
                }

            override fun getView(i: Int, v: View?, parent: ViewGroup) = swatch(i)

            override fun getDropDownView(i: Int, v: View?, parent: ViewGroup) = swatch(i)
        }
    color.setSelection(
        palette.values.indexOfFirst { Color.parseColor(it) == p?.color }.coerceAtLeast(0)
    )
    val error = label("", 14, WARN)
    listOf(name, label("Meshtastic node ID"), number, sender, label("Display colour"), color, error)
        .forEach { box.addView(it) }
    val dlg =
        AlertDialog.Builder(this)
            .setTitle((if (p == null) "Add " else "Edit ") + kinds[kind])
            .setView(ScrollView(this).apply { addView(box) })
            .setPositiveButton("Save", null)
            .setNegativeButton("Cancel", null)
            .create()
    if (p != null)
        box.addView(
            button("Delete profile") {
                ask("Delete ${p.name}?", "Remove this profile and its stored readings?", "Delete") {
                    val deleted = db.deleteProfile(p)
                    if (deleted) dlg.dismiss() else error.text = db.error
                }
            }
        )
    dlg.show()
    val save = dlg.getButton(-1)
    fun validate() {
        sender.isEnabled = app.senders.isNotEmpty()
        val n = node(number.text.toString())
        error.text =
            when {
                name.text.isBlank() -> "Enter a name."
                n == null -> "Enter eight hexadecimal digits. Zero and broadcast are reserved."
                n == app.local -> "This is the handheld."
                db.profileConflict(n, p) -> "Node already saved."
                else -> ""
            }
        save.isEnabled = error.text.isEmpty()
    }
    refreshDialog = {
        validate()
        if (error.text.isEmpty()) error.text = db.error
    }
    dlg.setOnDismissListener { refreshDialog = null }
    name.watch(::validate)
    number.watch(::validate)
    validate()
    save.setOnClickListener {
        validate()
        if (!save.isEnabled) return@setOnClickListener
        val n = node(number.text.toString())!!
        val chosen = Color.parseColor(palette.values.elementAt(color.selectedItemPosition))
        val value =
            if (p?.number == n) p.copy(name = name.text.toString().trim(), color = chosen)
            else Profile(n, name.text.toString().trim(), kind, chosen, p?.visible ?: true)
        val saved = db.saveProfile(value, p)
        if (saved) dlg.dismiss() else error.text = db.error
        refresh()
    }
}

fun MainActivity.statusPage(): View {
    val top = column()
    return page(top) {
        val origin = app.origin
        fun comparison(target: Point?) =
            if (origin == null || target == null) "Distance unavailable • Height unavailable"
            else "${distanceLabel(origin.distance(target))} · Height ${origin.height(target)}"
        top.removeAllViews()
        top.section(if (app.ready) "${app.receiverName} · ${id(app.local)}" else "Handheld")
        top.addView(label(app.status + " • Reference: ${app.source} • ${app.gpsWarning}", 14))
        if (app.ready) {
            val b = app.battery
            val p = app.receiver
            top.addView(
                label(
                    "Battery " +
                        (b?.let {
                            it.label() +
                                " · " +
                                (it.time?.let { c -> age(c.rx) } ?: "Cached • age unknown")
                        } ?: "Unavailable") +
                        "\nReceiver GPS: " +
                        (p?.let { it.time.source?.let(::date) ?: "Time unknown" }
                            ?: "Unavailable") +
                        if (app.phone && p != null) "\n" + comparison(p) else "",
                    14,
                )
            )
            val warning = p?.time?.warning().orEmpty()
            if (warning.isNotBlank()) top.addView(label("Origin • $warning", 14, WARN))
        }
        if (db.profiles.isEmpty()) addView(label("Add a profile in Tracking"))
        for (p in db.profiles) {
            section("${symbols[p.kind]} ${p.name} · ${id(p.number)}")
            (getChildAt(childCount - 1) as TextView).setTextColor(p.color)
            addView(
                toggle("Show on Map", p.visible) {
                    db.commitSettings { profiles[profiles.indexOf(p)] = p.copy(visible = it) }
                }.apply { tag = "visibility-${p.number}" }
            )
            if (!p.visible) continue
            fun saved(t: Long?) = if (!app.ready || (t ?: 0) < app.started) " · Saved" else ""
            val b = p.battery
            addView(
                label(
                    "Battery • " +
                        (b?.label() ?: "Unavailable") +
                        saved(b?.time?.rx).takeIf { b != null }.orEmpty() +
                        (b?.time?.let { "\n" + it.details("Sample") } ?: "")
                )
            )
            val fix = p.point
            addView(
                label(
                    "Last position • " +
                        (fix?.let {
                            date(it.time.rx) + saved(it.time.rx) + "\n" + it.time.details("GPS fix")
                        } ?: "Never received")
                )
            )
            if (p.noFix) addView(label("No fix", 14, WARN))
            fix?.time?.warning()?.takeIf { it.isNotBlank() }?.let { addView(label(it, 14, WARN)) }
            addView(label(comparison(fix)))
        }
    }
}
