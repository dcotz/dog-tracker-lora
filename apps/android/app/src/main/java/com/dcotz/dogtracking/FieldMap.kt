package com.dcotz.dogtracking

import android.content.Context
import android.graphics.*
import android.view.*
import kotlin.math.*

val symbols = listOf("🐾", "🚶", "📡")

fun Profile.warning(app: Tracker) =
    listOfNotNull(
            if (!app.ready) "Disconnected"
            else if (number != app.store.selected || (point?.time?.rx ?: 0) < app.started) "Saved"
            else null,
            if (noFix) "No fix" else null,
            point?.time?.warning()?.ifEmpty { null },
        )
        .joinToString(" • ")

class FieldMap(context: Context, val app: Tracker) : View(context) {
    private val maps = app.maps
    private val d = resources.displayMetrics.density
    private var u = 0.5
    private var v = 0.5
    private var zoom = 2.0
    private var angle = 0f
    private var prior = 0f
    private val pixels
        get() = 256 * d * 2.0.pow(zoom)

    private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val hits = mutableMapOf<Long, PointF>()
    internal val drawnNodeIds get() = hits.keys.toList()
    private var previous: Set<Long>? = null
    private var reset = -1
    private var source = ""
    private val profiles
        get() =
            app.store.profiles.filter { it.visible && it.point != null && it.number != app.local }

    private fun points() = profiles.mapNotNull { it.point } + listOfNotNull(app.origin)

    fun refresh() {
        if (width == 0) return
        val ids =
            profiles.map { it.number }.toSet() + if (app.origin != null) setOf(0L) else emptySet()
        if (maps.offline && reset != maps.cameraReset) saved()
        else if (!maps.offline && (ids != previous || source != app.source)) fit()
        previous = ids
        reset = maps.cameraReset
        source = app.source
        invalidate()
    }

    fun saved() {
        maps.area?.bounds?.let { fit(listOf(it.nw, it.se)) }
    }

    fun fit(items: List<Point> = points()) {
        if (items.isEmpty() || width == 0) return
        val start = x(items.first().lon)
        val xs = items.map { start + wrap(x(it.lon) - start) }
        val ys = items.map { y(it.lat) }
        u = (xs.min() + xs.max()) / 2
        v = (ys.min() + ys.max()) / 2
        angle = 0f
        val scale =
            min(
                (width - 88 * d).coerceAtLeast(1f) / max(xs.max() - xs.min(), 1e-7),
                (height - 250 * d).coerceAtLeast(1f) / max(ys.max() - ys.min(), 1e-7),
            )
        zoom = log2(scale / (256 * d)).coerceIn(1.0, 17.0)
        invalidate()
    }

    fun bounds(): Bounds {
        val a = Math.toRadians(angle.toDouble())
        val dx = (width * abs(cos(a)) + height * abs(sin(a))) / 2 / pixels
        val dy = (height * abs(cos(a)) + width * abs(sin(a))) / 2 / pixels
        return Bounds(geo(u - dx, v - dy), geo(u + dx, v + dy))
    }

    private fun xy(p: Point, rotate: Boolean = true): PointF {
        val dx = wrap(x(p.lon) - u) * pixels
        val dy = (y(p.lat) - v) * pixels
        val a = if (rotate) Math.toRadians(angle.toDouble()) else 0.0
        return PointF(
            width / 2f + (dx * cos(a) - dy * sin(a)).toFloat(),
            height / 2f + (dx * sin(a) + dy * cos(a)).toFloat(),
        )
    }

    private val pinch =
        ScaleGestureDetector(
            context,
            object : ScaleGestureDetector.SimpleOnScaleGestureListener() {
                override fun onScale(g: ScaleGestureDetector): Boolean {
                    zoom = (zoom + log2(g.scaleFactor.toDouble())).coerceIn(1.0, 19.0)
                    invalidate()
                    return true
                }
            },
        )
    private val drag =
        GestureDetector(
            context,
            object : GestureDetector.SimpleOnGestureListener() {
                override fun onDown(e: MotionEvent) = true

                override fun onScroll(
                    e: MotionEvent?,
                    next: MotionEvent,
                    dx: Float,
                    dy: Float,
                ): Boolean {
                    val a = Math.toRadians(angle.toDouble())
                    u += (dx * cos(a) + dy * sin(a)) / pixels
                    v = (v + (dy * cos(a) - dx * sin(a)) / pixels).coerceIn(0.0, 1.0)
                    invalidate()
                    return true
                }

                override fun onSingleTapUp(e: MotionEvent): Boolean {
                    hits.entries
                        .reversed()
                        .minByOrNull { hypot(it.value.x - e.x, it.value.y - e.y) }
                        ?.let {
                            if (hypot(it.value.x - e.x, it.value.y - e.y) < 26 * d) {
                                app.store.commitSettings { selected = it.key }
                                invalidate()
                            }
                        }
                    performClick()
                    return true
                }
            },
        )

    override fun performClick(): Boolean {
        super.performClick()
        return true
    }

    override fun onTouchEvent(e: MotionEvent): Boolean {
        pinch.onTouchEvent(e)
        drag.onTouchEvent(e)
        if (e.pointerCount == 2) {
            val a =
                Math.toDegrees(atan2((e.getY(1) - e.y).toDouble(), (e.getX(1) - e.x).toDouble()))
                    .toFloat()
            if (e.actionMasked == MotionEvent.ACTION_MOVE) angle += a - prior
            prior = a
            invalidate()
        }
        return true
    }

    private fun base(c: Canvas) {
        c.drawColor(0xffccd2d6.toInt())
        c.save()
        c.rotate(angle, width / 2f, height / 2f)
        val area = maps.area
        if (maps.offline && area != null) {
            val a = xy(area.bounds.nw, false)
            val b = xy(area.bounds.se, false)
            val rect = RectF(a.x, a.y, b.x, b.y)
            c.clipRect(rect)
            c.drawColor(0xfffaf8ed.toInt())
            paint.style = Paint.Style.STROKE
            for (road in area.roads) {
                paint.color = road.color
                paint.strokeWidth = 2 * d
                paint.pathEffect =
                    if (road.trail) DashPathEffect(floatArrayOf(d * 5, d * 4), 0f) else null
                val path = Path()
                road.points.forEachIndexed { i, p ->
                    val q = xy(p, false)
                    if (i == 0) path.moveTo(q.x, q.y) else path.lineTo(q.x, q.y)
                }
                c.drawPath(path, paint)
            }
            paint.pathEffect = null
            paint.color = 0xff008577.toInt()
            paint.strokeWidth = 5 * d
            c.drawRect(rect, paint)
        } else {
            val z = zoom.toInt()
            val n = 1 shl z
            val tile = (pixels / n).toFloat()
            val span = ceil(hypot(width.toDouble(), height.toDouble()) / 2 / tile).toInt() + 1
            val cx = floor(u * n).toInt()
            val cy = floor(v * n).toInt()
            val clip = c.clipBounds
            for (i in cx - span..cx + span) for (j in max(0, cy - span)..min(n - 1, cy + span)) {
                val left = width / 2f + ((i - u * n) * tile).toFloat()
                val top = height / 2f + ((j - v * n) * tile).toFloat()
                val dst = RectF(left, top, left + tile + 1, top + tile + 1)
                if (!RectF.intersects(dst, RectF(clip))) continue
                val image = maps.tile("$z/${Math.floorMod(i,n)}/$j") { invalidate() } ?: continue
                c.drawBitmap(image, null, dst, null)
            }
        }
        c.restore()
    }

    private fun label(c: Canvas, q: PointF, lines: List<String>) {
        paint.style = Paint.Style.FILL
        paint.textSize = 12 * d
        paint.textAlign = Paint.Align.CENTER
        val half = lines.maxOf { paint.measureText(it) } / 2 + 5 * d
        paint.color = 0xe6202c35.toInt()
        c.drawRoundRect(
            q.x - half,
            q.y - d * (lines.size * 16 + 5),
            q.x + half,
            q.y,
            5 * d,
            5 * d,
            paint,
        )
        paint.color = Color.WHITE
        lines.forEachIndexed { i, s ->
            c.drawText(s, q.x, q.y - d * (5 + (lines.lastIndex - i) * 16), paint)
        }
    }

    private fun dot(c: Canvas, q: PointF, color: Int, symbol: String) {
        paint.style = Paint.Style.FILL
        paint.color = Color.WHITE
        c.drawCircle(q.x, q.y, 17 * d, paint)
        paint.color = color
        c.drawCircle(q.x, q.y, 15 * d, paint)
        paint.textAlign = Paint.Align.CENTER
        paint.textSize = 17 * d
        paint.color = Color.WHITE
        c.drawText(symbol, q.x, q.y + 6 * d, paint)
    }

    override fun onDraw(c: Canvas) {
        base(c)
        hits.clear()
        val p = app.origin
        val target = app.selected?.takeIf { it.visible }?.point
        if (p != null) {
            val a = xy(p)
            if (app.phone)
                app.sensors.heading(false)?.let {
                    paint.style = Paint.Style.FILL
                    paint.color = 0x552569f5
                    c.drawArc(
                        a.x - 72 * d,
                        a.y - 72 * d,
                        a.x + 72 * d,
                        a.y + 72 * d,
                        angle + it.toFloat() - 115,
                        50f,
                        true,
                        paint,
                    )
                }
            if (target != null) {
                val b = xy(target)
                paint.style = Paint.Style.STROKE
                paint.pathEffect = DashPathEffect(floatArrayOf(5 * d, 4 * d), 0f)
                for (color in listOf(Color.WHITE, Color.BLACK)) {
                    paint.color = color
                    paint.strokeWidth = if (color == Color.WHITE) 4 * d else 2 * d
                    c.drawLine(a.x, a.y, b.x, b.y, paint)
                }
                paint.pathEffect = null
                val near = hypot(a.x - b.x, a.y - b.y) < 135 * d
                label(
                    c,
                    PointF((a.x + b.x) / 2, (a.y + b.y) / 2 + (if (near) 55 else 6) * d),
                    listOf(distanceLabel(p.distance(target))),
                )
            }
            dot(c, a, 0xff182833.toInt(), "👤")
        }
        for (profile in profiles.sortedBy { it.number == app.store.selected }) {
            val fix = profile.point ?: continue
            val q = xy(fix)
            hits[profile.number] = q
            dot(c, q, profile.color, symbols[profile.kind])
            label(
                c,
                PointF(q.x, q.y - 19 * d),
                listOf(profile.name.take(22), age(fix.time.rx), profile.warning(app)).filter {
                    it.isNotEmpty()
                },
            )
        }
    }
}
