package com.dcotz.dogtracking

import android.graphics.*
import android.util.AtomicFile
import android.util.LruCache
import java.net.*
import java.util.concurrent.Executors
import kotlin.math.*
import org.json.*

/** Normalized Web Mercator, with wrapping relative to the camera. */
fun x(lon: Double) = (lon + 180) / 360

fun y(lat: Double) = (1 - asinh(tan(Math.toRadians(lat.coerceIn(-85.0511, 85.0511)))) / PI) / 2

fun geo(u: Double, v: Double) =
    Point(Math.toDegrees(atan(sinh(PI * (1 - 2 * v)))), (u - floor(u)) * 360 - 180)

fun wrap(delta: Double) = delta - round(delta)

data class Bounds(val nw: Point, val se: Point) {
    val width = nw.distance(Point(nw.lat, se.lon))
    val height = nw.distance(Point(se.lat, nw.lon))
    val valid
        get() =
            width in 1.0..8000.0 && height in 1.0..8000.0 && se.lon > nw.lon && se.lon - nw.lon < 2

    fun box() = "${se.lat},${nw.lon},${nw.lat},${se.lon}"
}

data class Road(val color: Int, val trail: Boolean, val points: List<Point>)

class Area(data: JSONObject) {
    val bounds =
        Bounds(
            Point(data.getDouble("n"), data.getDouble("w")),
            Point(data.getDouble("s"), data.getDouble("e")),
        )
    val roads = mutableListOf<Road>()

    init {
        val elements = data.getJSONArray("elements")
        for (i in 0 until elements.length()) {
            val way = elements.getJSONObject(i)
            val tags = way.optJSONObject("tags") ?: continue
            val g = way.optJSONArray("geometry") ?: continue
            val type = tags.optString("highway")
            val trail = type in setOf("track", "footway", "path", "steps", "bridleway", "cycleway")
            val color =
                when {
                    trail -> "#92562E"
                    tags.has("waterway") || tags.optString("natural") == "water" -> "#278BD1"
                    type in setOf("trunk", "primary", "secondary", "motorway") -> "#EC8726"
                    else -> "#899197"
                }
            val points =
                (0 until g.length()).map { j ->
                    val p = g.getJSONObject(j)
                    Point(p.getDouble("lat"), p.getDouble("lon"))
                }
            roads.add(Road(Color.parseColor(color), trail, points))
        }
    }
}

private fun connection(url: String) =
    (URL(url).openConnection() as HttpURLConnection).apply {
        connectTimeout = 12000
        readTimeout = 40000
        setRequestProperty(
            "User-Agent",
            "DogTrackingAndroid/0.1 (https://github.com/dcotz/dog-tracker-lora)",
        )
    }

class Maps(val app: Tracker) {
    private val file = AtomicFile(app.noBackupFilesDir.resolve("area.json"))
    private val pool = Executors.newFixedThreadPool(3)
    private val tiles =
        object : LruCache<String, Bitmap>(12 * 1024 * 1024) {
            override fun sizeOf(key: String, value: Bitmap) = value.byteCount
        }
    private val pending = mutableSetOf<String>()
    private val failed = mutableMapOf<String, Long>()
    var hybrid = false
    var key = ""
    var area: Area? = null
    var progress = ""
    var issue = ""
    var busy = false
    var cameraReset = 0
    val offline
        get() = app.store.offline

    init {
        runCatching {
                android.net.http.HttpResponseCache.install(
                    app.cacheDir.resolve("streets"),
                    64L * 1024 * 1024,
                )
            }
            .onFailure { issue = "Map cache unavailable" }
        if (file.baseFile.exists() || file.baseFile.resolveSibling("area.json.bak").exists()) {
            busy = true
            pool.execute {
                val saved =
                    runCatching { Area(JSONObject(file.readFully().decodeToString())) }.getOrNull()
                app.handler.post {
                    area = saved
                    busy = false
                    if (saved == null) progress = "Saved map unreadable. Replace it manually."
                    if (offline) cameraReset++
                }
            }
        }
    }

    fun use(enabled: Boolean) {
        app.store.offline = enabled
        app.store.save()
        if (enabled) cameraReset++
    }

    fun remove() {
        if (busy) return
        file.delete()
        if (file.baseFile.exists()) {
            progress = "Cannot delete map"
            return
        }
        area = null
        progress = ""
        use(false)
    }

    // One explicit, small Overpass query. Never prefetch or archive imagery.
    fun download(b: Bounds) {
        if (!b.valid || busy) return
        busy = true
        progress = "Downloading…"
        pool.execute {
            val result = runCatching {
                val query =
                    "[out:json][timeout:30][bbox:${b.box()}];(way[highway];way[waterway];way[natural=water];);out geom;"
                val c =
                    connection(
                        "https://overpass-api.de/api/interpreter?data=" +
                            URLEncoder.encode(query, "UTF-8")
                    )
                c.useCaches = false
                val raw =
                    c.inputStream.bufferedReader().use { reader ->
                        val s = StringBuilder()
                        val buf = CharArray(8192)
                        while (true) {
                            val n = reader.read(buf)
                            if (n < 0) break
                            s.append(buf, 0, n)
                            require(s.length < 5000000)
                            if (s.length % 65536 < 8192) {
                                val size = s.length / 1024
                                app.handler.post { progress = "Downloading • $size KB" }
                            }
                        }
                        s.toString()
                    }
                val json =
                    JSONObject(raw)
                        .put("n", b.nw.lat)
                        .put("w", b.nw.lon)
                        .put("s", b.se.lat)
                        .put("e", b.se.lon)
                require(!json.has("remark"))
                val parsed = Area(json)
                require(parsed.roads.isNotEmpty())
                val out = file.startWrite()
                try {
                    out.write(json.toString().toByteArray())
                    file.finishWrite(out)
                } catch (e: Exception) {
                    file.failWrite(out)
                    throw e
                }
                parsed
            }
            app.handler.post {
                busy = false
                result
                    .onSuccess {
                        area = it
                        progress = "Area saved"
                        use(true)
                    }
                    .onFailure {
                        progress =
                            "Download failed. Check network and storage or try a smaller area."
                    }
            }
        }
    }

    fun tile(path: String, refresh: () -> Unit): Bitmap? {
        if (offline || !app.foreground || app.sensors.tab != 0) return null
        val imagery = hybrid
        val id = "$imagery/$path"
        tiles.get(id)?.let {
            return it
        }
        if (pending.size >= 10 || (failed[id] ?: 0) > now() || !pending.add(id)) return null
        val url =
            if (imagery) "https://api.maptiler.com/maps/hybrid-v4/256/$path.png?key=$key"
            else "https://tile.openstreetmap.org/$path.png"
        pool.execute {
            val image =
                runCatching {
                        val c = connection(url)
                        c.useCaches = !imagery
                        c.inputStream.use { BitmapFactory.decodeStream(it) }
                    }
                    .getOrNull()
            app.handler.post {
                pending.remove(id)
                if (image != null) {
                    tiles.put(id, image)
                    issue = ""
                } else {
                    failed[id] = now() + 30
                    issue =
                        if (imagery) "Check network or Hybrid key"
                        else "Map unavailable • check network"
                }
                refresh()
            }
        }
        return null
    }
}
