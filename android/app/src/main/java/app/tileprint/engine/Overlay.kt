package app.tileprint.engine

import app.tileprint.core.Paper
import app.tileprint.core.PlannedPage
import app.tileprint.core.TileLayout
import com.tom_roush.pdfbox.pdmodel.PDPageContentStream
import com.tom_roush.pdfbox.util.Matrix as PdfMatrix
import java.time.LocalDate
import java.util.Locale
import kotlin.math.max
import kotlin.math.min

data class OverlayOptions(
    val numbering: String = "seq",
    val cropMarks: Boolean = true,
    val overlapTicks: Boolean = true,
    val footer: Boolean = true,
    val scaleBar: Boolean = true,
    val imperialBar: Boolean = false,
    val footerName: String = "",
    val scaleText: String = "",
    val language: String = "en",
)

/** Per-sheet vector furniture: frame, neighbour arrows, ticks, footer. Port of overlay.py. */
object Overlay {
    private const val MM = Paper.PT_PER_MM.toFloat()
    private val STRINGS = mapOf(
        "en" to mapOf("page_of" to "Page %d of %d", "row_col" to "row %d, col %d", "scale" to "Scale ×%s"),
        "ar" to mapOf("page_of" to "صفحة %d من %d", "row_col" to "صف %d، عمود %d", "scale" to "المقياس ×%s"),
    )

    private fun PDPageContentStream.line(x1: Float, y1: Float, x2: Float, y2: Float) {
        moveTo(x1, y1); lineTo(x2, y2); stroke()
    }

    private fun PDPageContentStream.triangle(cx: Float, cy: Float, size: Float, dir: String) {
        val h = size / 2
        val p = when (dir) {
            "left" -> floatArrayOf(cx + h, cy - h, cx + h, cy + h, cx - h, cy)
            "right" -> floatArrayOf(cx - h, cy - h, cx - h, cy + h, cx + h, cy)
            "up" -> floatArrayOf(cx - h, cy - h, cx + h, cy - h, cx, cy + h)
            else -> floatArrayOf(cx - h, cy + h, cx + h, cy + h, cx, cy - h)
        }
        setNonStrokingColor(0f)
        moveTo(p[0], p[1]); lineTo(p[2], p[3]); lineTo(p[4], p[5]); closePath(); fill()
    }

    /** Real overlap with each neighbour (smart cuts can make it larger than nominal). */
    private fun overlaps(l: TileLayout, row: Int, col: Int): Map<String, Float> {
        val out = HashMap<String, Float>()
        if (col > 0) out["left"] = (l.xs[col - 1] + l.frameW - l.xs[col]).toFloat()
        if (col < l.cols - 1) out["right"] = (l.xs[col] + l.frameW - l.xs[col + 1]).toFloat()
        if (row > 0) out["up"] = (l.ys[row - 1] + l.frameH - l.ys[row]).toFloat()
        if (row < l.rows - 1) out["down"] = (l.ys[row] + l.frameH - l.ys[row + 1]).toFloat()
        return out
    }

    /** Text that sits where the frame reaches the paper edge stays this far inside. */
    private const val SAFE_EDGE = 6f * MM

    /** Page direction -> direction in the band's own (rotated) frame. */
    private val LOCAL_DIR: Map<String, Map<String, String>> = mapOf(
        "top" to mapOf("left" to "left", "right" to "right", "up" to "up", "down" to "down"),
        "bottom" to mapOf("left" to "left", "right" to "right", "up" to "up", "down" to "down"),
        "left" to mapOf("up" to "right", "down" to "left", "left" to "up", "right" to "down"),     // band rotated 90° CCW
        "right" to mapOf("down" to "right", "up" to "left", "right" to "up", "left" to "down"),    // band rotated 90° CW
    )

    /**
     * The arrow band: current page in the middle, neighbour arrows around it. Drawn in a local frame
     * (u along the band, v across, away from the frame) so one routine serves all four edges.
     */
    private fun drawBand(cs: PDPageContentStream, f: PdfFonts, layout: TileLayout, page: PlannedPage,
                         opt: OverlayOptions, host: String, tf: DoubleArray, ff: DoubleArray) {
        val x0 = tf[0].toFloat(); val y0 = tf[1].toFloat(); val x1 = tf[2].toFloat(); val y1 = tf[3].toFloat()
        val fx0 = ff[0].toFloat(); val fy0 = ff[1].toFloat(); val fx1 = ff[2].toFloat(); val fy1 = ff[3].toFloat()
        val pw = layout.paperW.toFloat(); val ph = layout.paperH.toFloat()
        val hdr = layout.header.toFloat()

        val length: Float; val ox: Float; val oy: Float; val rot: Int; var padA: Float; var padB: Float
        when (host) {
            "top" -> { length = fx1 - fx0; ox = fx0; oy = y1; rot = 0; padA = SAFE_EDGE - fx0; padB = SAFE_EDGE - (pw - fx1) }
            "bottom" -> { length = fx1 - fx0; ox = fx0; oy = y0 - hdr; rot = 0; padA = SAFE_EDGE - fx0; padB = SAFE_EDGE - (pw - fx1) }
            "left" -> { length = fy1 - fy0; ox = x0; oy = fy0; rot = 90; padA = SAFE_EDGE - fy0; padB = SAFE_EDGE - (ph - fy1) }
            else -> { length = fy1 - fy0; ox = x1; oy = fy1; rot = -90; padA = SAFE_EDGE - (ph - fy1); padB = SAFE_EDGE - fy0 }
        }
        padA = max(0f, padA); padB = max(0f, padB)

        val dirMap = LOCAL_DIR.getValue(host)
        val nb = HashMap<String, String>()
        for ((k, v) in page.neighbors) nb[dirMap.getValue(k)] = v

        cs.saveGraphicsState()
        // local (u, v) -> page: identity / 90° CCW (x' = -v, y' = u) / 90° CW (x' = v, y' = -u), all translated to the origin
        when (rot) {
            0 -> cs.transform(PdfMatrix(1f, 0f, 0f, 1f, ox, oy))
            90 -> cs.transform(PdfMatrix(0f, 1f, -1f, 0f, ox, oy))
            else -> cs.transform(PdfMatrix(0f, -1f, 1f, 0f, ox, oy))
        }
        cs.setStrokingColor(0f); cs.setNonStrokingColor(0f)

        val fs = max(6f, min(11f, hdr * 0.55f))
        val tri = fs * 0.8f
        val base = (hdr - fs * 0.72f) / 2 - 0.5f
        val mid = base + fs * 0.36f
        val inset = 3 * MM
        val cxp = length / 2
        val centerTxt = if (opt.numbering == "rc") page.label else page.number.toString()
        val small = if (opt.numbering == "seq") "/ ${page.total}" else "${page.number}/${page.total}"
        val bigFs = fs * 1.35f
        val wBig = PdfText.width(centerTxt, bigFs, true, f)
        val wSmall = PdfText.width(small, fs * 0.8f, false, f)
        val totalW = wBig + 3 + wSmall
        PdfText.draw(cs, f, cxp - totalW / 2, base - 0.5f, centerTxt, bigFs, true)
        PdfText.draw(cs, f, cxp - totalW / 2 + wBig + 3, base, small, fs * 0.8f)
        val leftEdge = cxp - totalW / 2
        val rightEdge = cxp + totalW / 2
        val gap = 2.5f
        val aEnd = inset + padA
        val bEnd = length - inset - padB
        nb["left"]?.let {
            cs.triangle(aEnd + tri / 2, mid, tri, "left")
            PdfText.draw(cs, f, aEnd + tri + gap, base, it, fs, true)
        }
        nb["right"]?.let {
            PdfText.draw(cs, f, bEnd - tri - gap, base, it, fs, true, PdfText.Align.RIGHT)
            cs.triangle(bEnd - tri / 2, mid, tri, "right")
        }
        nb["up"]?.let {
            val wt = PdfText.width(it, fs, true, f)
            val xr = leftEdge - 8
            PdfText.draw(cs, f, xr, base, it, fs, true, PdfText.Align.RIGHT)
            cs.triangle(xr - wt - gap - tri / 2, mid, tri, "up")
        }
        nb["down"]?.let {
            val xl = rightEdge + 8
            cs.triangle(xl + tri / 2, mid, tri, "down")
            PdfText.draw(cs, f, xl + tri + gap, base, it, fs, true)
        }
        cs.restoreGraphicsState()
    }

    /** The thin cut frame; a side lying on the paper edge (no margin there) is not drawn. */
    private fun frameLines(cs: PDPageContentStream, x0: Float, y0: Float, x1: Float, y1: Float, pw: Float, ph: Float) {
        val eps = 0.25f
        val l = x0 > eps; val r = x1 < pw - eps; val b = y0 > eps; val t = y1 < ph - eps
        if (l && r && b && t) {
            cs.addRect(x0, y0, x1 - x0, y1 - y0); cs.stroke()
            return
        }
        cs.setLineCapStyle(2)                                    // square caps keep the corners closed
        if (l) cs.line(x0, y0, x0, y1)
        if (r) cs.line(x1, y0, x1, y1)
        if (b) cs.line(x0, y0, x1, y0)
        if (t) cs.line(x0, y1, x1, y1)
        cs.setLineCapStyle(0)
    }

    fun draw(cs: PDPageContentStream, f: PdfFonts, layout: TileLayout, page: PlannedPage, opt: OverlayOptions) {
        val tf = layout.tileFrame(page.tile)                     // this sheet's cut frame
        val x0 = tf[0].toFloat(); val y0 = tf[1].toFloat(); val x1 = tf[2].toFloat(); val y1 = tf[3].toFloat()
        val ff = layout.frame                                      // the full printable rectangle
        val fx0 = ff[0].toFloat(); val fx1 = ff[2].toFloat()
        val pw = layout.paperW.toFloat(); val ph = layout.paperH.toFloat()
        val m = layout.margin.toFloat()
        val hdr = layout.header.toFloat()
        val sides = layout.sides
        val host = layout.host
        val ins = layout.insets                                    // room between the paper edge and the frame, per edge
        val room = mapOf("left" to ins[0].toFloat(), "bottom" to ins[1].toFloat(), "right" to ins[2].toFloat(), "top" to ins[3].toFloat())

        // thin frame
        cs.setStrokingColor(0f); cs.setNonStrokingColor(0f)
        cs.setLineWidth(0.4f)
        frameLines(cs, x0, y0, x1, y1, pw, ph)

        // crop marks (only on edges that have room for them)
        if (opt.cropMarks) {
            val gap = 1f * MM
            fun markLen(side: String): Float {
                val r = room.getValue(side)
                if (r < 3 * MM) return 0f
                val ln = max(min(r - 1 * MM, 5 * MM) - 1f * MM, 1.5f * MM)
                return if (side == host) min(ln, 2.5f * MM) else ln       // short inside the arrow band
            }
            cs.setLineWidth(0.3f)
            val lb = markLen("bottom"); val lt = markLen("top"); val ll = markLen("left"); val lr = markLen("right")
            for (x in floatArrayOf(x0, x1)) {
                if (lb > 0f) cs.line(x, y0 - gap, x, y0 - gap - lb)
                if (lt > 0f) cs.line(x, y1 + gap, x, y1 + gap + lt)
            }
            for (y in floatArrayOf(y0, y1)) {
                if (ll > 0f) cs.line(x0 - gap, y, x0 - gap - ll, y)
                if (lr > 0f) cs.line(x1 + gap, y, x1 + gap + lr, y)
            }
        }

        // overlap ticks: short marks in the margins only (the content area stays clean);
        // on the edge that hosts the arrow band they start beyond the band
        if (opt.overlapTicks && layout.overlap > 1e-6 && m >= 3 * MM) {
            val ov = overlaps(layout, page.tile.row, page.tile.col)
            val gap = 1f * MM
            val ln = max(min(m - 1 * MM, 4 * MM) - 1f * MM, 1.5f * MM)
            val offB = if (host == "bottom") hdr else 0f
            val offL = if (host == "left") hdr else 0f
            val offR = if (host == "right") hdr else 0f
            cs.setStrokingColor(0.35f); cs.setLineWidth(0.5f)
            val xs = ArrayList<Float>(); val ys = ArrayList<Float>()
            if ("left" in page.neighbors) ov["left"]?.let { xs.add(x0 + it) }
            if ("right" in page.neighbors) ov["right"]?.let { xs.add(x1 - it) }
            if ("up" in page.neighbors) ov["up"]?.let { ys.add(y1 - it) }
            if ("down" in page.neighbors) ov["down"]?.let { ys.add(y0 + it) }
            if ("bottom" in sides) for (x in xs) cs.line(x, y0 - gap - offB, x, y0 - gap - offB - ln)
            for (y in ys) {
                if ("left" in sides) cs.line(x0 - gap - offL, y, x0 - gap - offL - ln, y)
                if ("right" in sides) cs.line(x1 + gap + offR, y, x1 + gap + offR + ln, y)
            }
            cs.setStrokingColor(0f); cs.setLineWidth(0.4f)
        }

        // arrow band: neighbour arrows + current page, on the host edge
        if (host != null && hdr > 0) drawBand(cs, f, layout, page, opt, host, tf, ff)

        // footer (lives in the bottom margin, so it needs the bottom edge)
        if (opt.footer && "bottom" in sides && m >= 5 * MM) {
            val ft0 = max(fx0, SAFE_EDGE); val ft1 = min(fx1, pw - SAFE_EDGE)
            val fs = 6.5f
            val yb = m / 2 - fs * 0.35f
            val s = STRINGS[opt.language] ?: STRINGS.getValue("en")
            val leftW = (ft1 - ft0) * 0.38f
            if (opt.footerName.isNotEmpty()) {
                PdfText.draw(cs, f, ft0, yb, PdfText.fit(opt.footerName, fs, leftW, f), fs)
            }
            val midTxt = s.getValue("page_of").format(Locale.US, page.number, page.total) + "  (" +
                s.getValue("row_col").format(Locale.US, page.tile.row + 1, page.tile.col + 1) + ")"
            PdfText.draw(cs, f, (ft0 + ft1) / 2, yb, midTxt, fs, false, PdfText.Align.CENTER)
            val bits = ArrayList<String>()
            if (opt.scaleText.isNotEmpty()) bits.add(s.getValue("scale").format(Locale.US, opt.scaleText))
            bits.add(LocalDate.now().toString())
            val right = bits.joinToString("  ·  ")
            PdfText.draw(cs, f, ft1, yb, right, fs, false, PdfText.Align.RIGHT)
            if (opt.scaleBar) {
                val options = if (opt.imperialBar)
                    listOf(Triple(2 * 72f, "2", "in"), Triple(72f, "1", "in"))
                else listOf(Triple(5 * 10 * MM, "5", "cm"), Triple(3 * 10 * MM, "3", "cm"), Triple(2 * 10 * MM, "2", "cm"))
                val rw = PdfText.width(right, fs, false, f)
                val bx1 = ft1 - rw - 10
                val floor = (ft0 + ft1) / 2 + PdfText.width(midTxt, fs, false, f) / 2 + 12
                for ((length, v, u) in options) {
                    val label = "$v $u"
                    val bx0 = bx1 - length
                    if (bx0 - PdfText.width(label, fs * 0.9f, false, f) - 3 > floor) {
                        cs.setLineWidth(0.5f)
                        cs.line(bx0, yb + 1.0f, bx1, yb + 1.0f)
                        for (x in floatArrayOf(bx0, bx1)) cs.line(x, yb - 1.2f, x, yb + 3.2f)
                        PdfText.draw(cs, f, bx0 - 3, yb, label, fs * 0.9f, false, PdfText.Align.RIGHT)
                        break
                    }
                }
            }
        }
    }
}
