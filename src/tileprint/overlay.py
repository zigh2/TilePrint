"""Vector overlay drawn on every tile sheet (thin frame, neighbour arrows, guides, footer)."""
from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass
from typing import Optional

from reportlab.pdfgen import canvas

from .i18n import tr
from .layout import SIDES, PlannedPage, TileLayout
from .paper import PT_PER_CM, PT_PER_INCH, PT_PER_MM
from .textutil import draw_text, fit_text, register_fonts, text_width


@dataclass
class OverlayOptions:
    numbering: str = "seq"            # 'seq' | 'rc'
    crop_marks: bool = True
    overlap_guides: bool = True       # margin ticks showing where neighbouring sheets start
    footer: bool = True
    scale_bar: bool = True
    imperial_bar: bool = False        # 2 in bar instead of 5 cm
    footer_name: str = ""
    scale_text: str = ""              # e.g. "×2.50"; empty hides it
    language: str = "en"


def _triangle(c, cx: float, cy: float, size: float, direction: str) -> None:
    h = size / 2
    pts = {
        "left":  [(cx + h, cy - h), (cx + h, cy + h), (cx - h, cy)],
        "right": [(cx - h, cy - h), (cx - h, cy + h), (cx + h, cy)],
        "up":    [(cx - h, cy - h), (cx + h, cy - h), (cx, cy + h)],
        "down":  [(cx - h, cy + h), (cx + h, cy + h), (cx, cy - h)],
    }[direction]
    p = c.beginPath()
    p.moveTo(*pts[0])
    p.lineTo(*pts[1])
    p.lineTo(*pts[2])
    p.close()
    c.drawPath(p, stroke=0, fill=1)


def _actual_overlaps(layout: TileLayout, row: int, col: int) -> dict:
    """Real overlap with each neighbour (smart cuts can make it larger than nominal)."""
    fw, fh = layout.frame_w, layout.frame_h
    out = {}
    if col > 0:
        out["left"] = layout.xs[col - 1] + fw - layout.xs[col]
    if col < layout.cols - 1:
        out["right"] = layout.xs[col] + fw - layout.xs[col + 1]
    if row > 0:
        out["up"] = layout.ys[row - 1] + fh - layout.ys[row]
    if row < layout.rows - 1:
        out["down"] = layout.ys[row] + fh - layout.ys[row + 1]
    return out


SAFE_EDGE = 6 * PT_PER_MM        # text that sits where the frame reaches the paper edge stays this far inside

# page direction -> direction in the band's own (rotated) frame; see _draw_band
_LOCAL_DIR = {
    "top":    {"left": "left", "right": "right", "up": "up", "down": "down"},
    "bottom": {"left": "left", "right": "right", "up": "up", "down": "down"},
    "left":   {"up": "right", "down": "left", "left": "up", "right": "down"},     # band rotated 90° CCW
    "right":  {"down": "right", "up": "left", "right": "up", "left": "down"},     # band rotated 90° CW
}


def _draw_band(c, layout: TileLayout, page: PlannedPage, opt: OverlayOptions, host: str,
               tf: tuple, ff: tuple) -> None:
    """The arrow band: current page number in the middle, neighbour arrows around it.

    The band runs along the full printable length of its edge (it is cut away anyway), so it never
    collides above a narrow last sheet. It is drawn in a local frame (u along the band, v across, away
    from the frame) so the same code serves all four edges; left / right bands are rotated 90°.
    """
    x0, y0, x1, y1 = tf
    fx0, fy0, fx1, fy1 = ff
    pw, ph = layout.paper_w, layout.paper_h
    hdr = layout.header

    if host == "top":
        length, origin, rot = fx1 - fx0, (fx0, y1), 0
        pad_a, pad_b = SAFE_EDGE - fx0, SAFE_EDGE - (pw - fx1)
    elif host == "bottom":
        length, origin, rot = fx1 - fx0, (fx0, y0 - hdr), 0
        pad_a, pad_b = SAFE_EDGE - fx0, SAFE_EDGE - (pw - fx1)
    elif host == "left":
        length, origin, rot = fy1 - fy0, (x0, fy0), 90
        pad_a, pad_b = SAFE_EDGE - fy0, SAFE_EDGE - (ph - fy1)
    else:  # right
        length, origin, rot = fy1 - fy0, (x1, fy1), -90
        pad_a, pad_b = SAFE_EDGE - (ph - fy1), SAFE_EDGE - fy0
    pad_a, pad_b = max(0.0, pad_a), max(0.0, pad_b)

    nb = {_LOCAL_DIR[host][k]: v for k, v in page.neighbors.items()}

    c.saveState()
    c.translate(*origin)
    if rot:
        c.rotate(rot)
    c.setStrokeGray(0)
    c.setFillGray(0)

    fs = max(6.0, min(11.0, hdr * 0.55))
    tri = fs * 0.8
    base = (hdr - fs * 0.72) / 2 - 0.5                 # text baseline in the band
    mid = base + fs * 0.36
    inset = 3 * PT_PER_MM
    cxp = length / 2

    center_txt = page.label if opt.numbering == "rc" else f"{page.number}"
    small = f"/ {page.total}" if opt.numbering == "seq" else f"{page.number}/{page.total}"
    big_fs = fs * 1.35
    w_big = text_width(center_txt, big_fs, True)
    w_small = text_width(small, fs * 0.8)
    total_w = w_big + 3 + w_small
    draw_text(c, cxp - total_w / 2, base - 0.5, center_txt, big_fs, True)
    draw_text(c, cxp - total_w / 2 + w_big + 3, base, small, fs * 0.8)
    left_edge, right_edge = cxp - total_w / 2, cxp + total_w / 2

    gap = 2.5
    a_end, b_end = inset + pad_a, length - inset - pad_b
    # neighbours along the band, at its two ends
    if "left" in nb:
        _triangle(c, a_end + tri / 2, mid, tri, "left")
        draw_text(c, a_end + tri + gap, base, nb["left"], fs, True)
    if "right" in nb:
        draw_text(c, b_end - tri - gap, base, nb["right"], fs, True, align="right")
        _triangle(c, b_end - tri / 2, mid, tri, "right")
    # neighbours across the band, next to the page number
    if "up" in nb:
        t = nb["up"]
        wt = text_width(t, fs, True)
        xr = left_edge - 8
        draw_text(c, xr, base, t, fs, True, align="right")
        _triangle(c, xr - wt - gap - tri / 2, mid, tri, "up")
    if "down" in nb:
        t = nb["down"]
        xl = right_edge + 8
        _triangle(c, xl + tri / 2, mid, tri, "down")
        draw_text(c, xl + tri + gap, base, t, fs, True)
    c.restoreState()


def _frame_lines(c, x0: float, y0: float, x1: float, y1: float, pw: float, ph: float) -> None:
    """The thin cut frame. A side that lies on the paper edge (no margin there) is not drawn: there is
    nothing to cut, and a half-clipped hairline would only print as a smudge."""
    eps = 0.25
    sides = [("l", x0 > eps), ("r", x1 < pw - eps), ("b", y0 > eps), ("t", y1 < ph - eps)]
    if all(on for _k, on in sides):
        c.rect(x0, y0, x1 - x0, y1 - y0, stroke=1, fill=0)
        return
    on = {k for k, v in sides if v}
    c.setLineCap(2)                                   # square caps keep the corners closed
    if "l" in on:
        c.line(x0, y0, x0, y1)
    if "r" in on:
        c.line(x1, y0, x1, y1)
    if "b" in on:
        c.line(x0, y0, x1, y0)
    if "t" in on:
        c.line(x0, y1, x1, y1)
    c.setLineCap(0)


def draw_page_overlay(c: canvas.Canvas, layout: TileLayout, page: PlannedPage,
                      opt: OverlayOptions) -> None:
    x0, y0, x1, y1 = layout.tile_frame(page.tile)       # this sheet's cut frame
    ff = layout.frame                                     # the full printable rectangle
    fx0, _fy0, fx1, _fy1 = ff
    pw, ph = layout.paper_w, layout.paper_h
    m, hdr = layout.margin, layout.header
    sides, host = set(layout.sides), layout.host
    il, ib, ir, it = layout.insets                        # room between the paper edge and the frame, per edge
    room = {"left": il, "bottom": ib, "right": ir, "top": it}
    black = 0

    # ---- thin frame -------------------------------------------------------
    c.setStrokeGray(black)
    c.setFillGray(black)
    c.setLineWidth(0.4)
    _frame_lines(c, x0, y0, x1, y1, pw, ph)

    # ---- crop marks (only on edges that have room for them) -----------------
    if opt.crop_marks:
        gap = 1.0 * PT_PER_MM

        def mark_len(side: str) -> float:
            if room[side] < 3 * PT_PER_MM:
                return 0.0
            ln = max(min(room[side] - 1 * PT_PER_MM, 5 * PT_PER_MM) - 1.0 * PT_PER_MM, 1.5 * PT_PER_MM)
            return min(ln, 2.5 * PT_PER_MM) if side == host else ln     # short inside the arrow band

        c.setLineWidth(0.3)
        lb, lt, ll, lr = mark_len("bottom"), mark_len("top"), mark_len("left"), mark_len("right")
        for x in (x0, x1):
            if lb:
                c.line(x, y0 - gap, x, y0 - gap - lb)
            if lt:
                c.line(x, y1 + gap, x, y1 + gap + lt)
        for y in (y0, y1):
            if ll:
                c.line(x0 - gap, y, x0 - gap - ll, y)
            if lr:
                c.line(x1 + gap, y, x1 + gap + lr, y)

    # ---- overlap marks: short ticks in the margins only (the content area stays clean) --
    # A tick shows where the neighbouring sheet's frame edge falls, so sheets can be aligned
    # when gluing: line the neighbour's frame edge up with the tick on both ends.
    # On the edge that hosts the arrow band the ticks start beyond the band.
    if opt.overlap_guides and layout.overlap > 1e-6 and m >= 3 * PT_PER_MM:
        ov = _actual_overlaps(layout, page.tile.row, page.tile.col)
        gap, ln = 1.0 * PT_PER_MM, min(m - 1.0 * PT_PER_MM, 4 * PT_PER_MM) - 1.0 * PT_PER_MM
        ln = max(ln, 1.5 * PT_PER_MM)
        off = {s_: (hdr if s_ == host else 0.0) for s_ in SIDES}
        c.setStrokeGray(0.35)
        c.setLineWidth(0.5)
        xs, ys = [], []
        if "left" in page.neighbors and "left" in ov:
            xs.append(x0 + ov["left"])
        if "right" in page.neighbors and "right" in ov:
            xs.append(x1 - ov["right"])
        if "up" in page.neighbors and "up" in ov:
            ys.append(y1 - ov["up"])
        if "down" in page.neighbors and "down" in ov:
            ys.append(y0 + ov["down"])
        if "bottom" in sides:
            for x in xs:                               # below the frame
                c.line(x, y0 - gap - off["bottom"], x, y0 - gap - off["bottom"] - ln)
        for y in ys:                                   # left and right of the frame
            if "left" in sides:
                c.line(x0 - gap - off["left"], y, x0 - gap - off["left"] - ln, y)
            if "right" in sides:
                c.line(x1 + gap + off["right"], y, x1 + gap + off["right"] + ln, y)
        c.setStrokeGray(black)
        c.setLineWidth(0.4)

    # ---- arrow band: neighbour arrows + current page, on the host edge ----------------------------
    if host is not None and hdr > 0:
        _draw_band(c, layout, page, opt, host, (x0, y0, x1, y1), ff)

    # ---- footer (lives in the bottom margin, so it needs the bottom edge) --------------------------
    if opt.footer and "bottom" in sides and m >= 5 * PT_PER_MM:
        ft0, ft1 = max(fx0, SAFE_EDGE), min(fx1, pw - SAFE_EDGE)
        fs = 6.5
        yb = m / 2 - fs * 0.35
        lang = opt.language
        left_w = (ft1 - ft0) * 0.38
        name = fit_text(opt.footer_name, fs, left_w) if opt.footer_name else ""
        if name:
            draw_text(c, ft0, yb, name, fs)
        mid_txt = tr("page_of", lang, n=page.number, total=page.total) + "  (" + \
            tr("row_col", lang, r=page.tile.row + 1, c=page.tile.col + 1) + ")"
        draw_text(c, (ft0 + ft1) / 2, yb, mid_txt, fs, align="center")
        right_bits = []
        if opt.scale_text:
            right_bits.append(tr("scale", lang, s=opt.scale_text))
        right_bits.append(_dt.date.today().isoformat())
        right = "  ·  ".join(right_bits)
        draw_text(c, ft1, yb, right, fs, align="right")
        # real-size scale bar (prints 1:1 on the sheet = true poster length)
        if opt.scale_bar:
            options = ([(2 * PT_PER_INCH, "2", "in"), (1 * PT_PER_INCH, "1", "in")] if opt.imperial_bar
                       else [(5 * PT_PER_CM, "5", "cm"), (3 * PT_PER_CM, "3", "cm"), (2 * PT_PER_CM, "2", "cm")])
            rw = text_width(right, fs)
            bx1 = ft1 - rw - 10
            floor = (ft0 + ft1) / 2 + text_width(mid_txt, fs) / 2 + 12
            for length, v, u in options:
                label = tr("real_length", lang, v=v, u=u)
                bx0 = bx1 - length
                if bx0 - text_width(label, fs * 0.9) - 3 > floor:
                    c.setLineWidth(0.5)
                    c.line(bx0, yb + 1.0, bx1, yb + 1.0)
                    for x in (bx0, bx1):
                        c.line(x, yb - 1.2, x, yb + 3.2)
                    draw_text(c, bx0 - 3, yb, label, fs * 0.9, align="right")
                    break


def build_overlay_pdf(path: str, layout: TileLayout, pages: list[PlannedPage],
                      opt: OverlayOptions) -> None:
    register_fonts()
    c = canvas.Canvas(path, pagesize=(layout.paper_w, layout.paper_h), pageCompression=1)
    c.setTitle("TilePrint overlay")
    for page in pages:
        draw_page_overlay(c, layout, page, opt)
        c.showPage()
    c.save()
