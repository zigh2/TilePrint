"""Pure geometry for splitting a large poster into printable tiles.

Coordinate conventions
----------------------
* *Poster space*: origin top-left, x to the right, y DOWN, units = PDF points.
  The poster is the final-size sheet (e.g. A0) that gets cut into tiles.
* *Page space*: PDF native, origin bottom-left, y UP, units = points.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional, Sequence

EPS = 1e-6


# --------------------------------------------------------------------------- #
# content placement
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Placement:
    """Where the source page lands on the poster (poster space)."""
    sx: float          # horizontal scale: source pt -> poster pt
    sy: float          # vertical scale
    x: float           # left edge of the scaled content
    y: float           # top edge of the scaled content
    width: float       # scaled content width
    height: float      # scaled content height


def place_content(src_w: float, src_h: float, poster_w: float, poster_h: float,
                  mode: str = "fit", offset: tuple[float, float] = (0.0, 0.0)) -> Placement:
    """Scale the source onto the poster.

    mode: 'fit' (whole source visible, aspect kept), 'fill' (poster fully covered,
    aspect kept, overflow cropped) or 'stretch' (aspect ignored).
    offset is an extra translation in poster points (used when dragging in the preview).
    """
    if src_w <= 0 or src_h <= 0:
        raise ValueError("source has zero size")
    if mode == "stretch":
        sx, sy = poster_w / src_w, poster_h / src_h
    elif mode == "fill":
        sx = sy = max(poster_w / src_w, poster_h / src_h)
    elif mode == "fit":
        sx = sy = min(poster_w / src_w, poster_h / src_h)
    else:
        raise ValueError(f"unknown scale mode {mode!r}")
    w, h = src_w * sx, src_h * sy
    return Placement(sx, sy, (poster_w - w) / 2 + offset[0], (poster_h - h) / 2 + offset[1], w, h)


def size_from_width(src_w: float, src_h: float, width: float) -> tuple[float, float]:
    """Poster (width, height) that keeps the source aspect ratio for a given width."""
    return width, width * src_h / src_w


def size_from_height(src_w: float, src_h: float, height: float) -> tuple[float, float]:
    return height * src_w / src_h, height


def effective_dpi(pixels: float, scaled_length_pt: float) -> float:
    """Print resolution of a raster image whose `pixels` span `scaled_length_pt` on the poster."""
    inches = scaled_length_pt / 72.0
    return pixels / inches if inches > 0 else float("inf")


# --------------------------------------------------------------------------- #
# numbering helpers
# --------------------------------------------------------------------------- #
def row_letters(n: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA ..."""
    s = ""
    n += 1
    while n > 0:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


# --------------------------------------------------------------------------- #
# sheet edges
# --------------------------------------------------------------------------- #
SIDES = ("top", "right", "bottom", "left")          # canonical order (clockwise from the top)
HOST_PRIORITY = ("top", "bottom", "left", "right")  # which edge carries the arrow / page-number band


def normalize_sides(sides: Optional[Sequence[str]]) -> tuple:
    """Canonical tuple of the info edges. None -> all four (the classic layout)."""
    if sides is None:
        return SIDES
    wanted = set(sides)
    return tuple(s for s in SIDES if s in wanted)


def host_side(sides: Optional[Sequence[str]]) -> Optional[str]:
    """The edge that carries the arrow band (page number + neighbour arrows), or None without info edges."""
    have = set(normalize_sides(sides))
    for s in HOST_PRIORITY:
        if s in have:
            return s
    return None


def edge_insets(margin: float, header: float, sides: Optional[Sequence[str]] = None) -> tuple:
    """(left, bottom, right, top) distance between the paper edge and the printable frame, page space.

    An *info edge* reserves `margin` (crop marks, overlap ticks, footer live there). The edge that hosts
    the arrow band reserves `header` more. An edge that is not an info edge reserves nothing, so the
    printable frame reaches the paper edge there.
    """
    have = set(normalize_sides(sides))
    host = host_side(sides)

    def inset(side: str) -> float:
        if side not in have:
            return 0.0
        return margin + (header if side == host else 0.0)

    return (inset("left"), inset("bottom"), inset("right"), inset("top"))


def frame_size(paper_w: float, paper_h: float, margin: float, header: float,
               sides: Optional[Sequence[str]] = None) -> tuple:
    """(width, height) of the printable frame. Same arithmetic order as the classic layout (margins first, then the band)."""
    have = set(normalize_sides(sides))
    host = host_side(sides)
    mw = (margin if "left" in have else 0.0) + (margin if "right" in have else 0.0)
    mh = (margin if "bottom" in have else 0.0) + (margin if "top" in have else 0.0)
    bw = header if host in ("left", "right") else 0.0
    bh = header if host in ("top", "bottom") else 0.0
    return (paper_w - mw - bw, paper_h - mh - bh)


# --------------------------------------------------------------------------- #
# tile layout
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Tile:
    row: int
    col: int
    x: float      # left, poster space
    y: float      # top, poster space
    w: float      # width of the poster area this sheet prints (<= the printable width)
    h: float      # height of that area (<= the printable height)

    @property
    def key(self) -> tuple[int, int]:
        return (self.row, self.col)


@dataclass(frozen=True)
class PlannedPage:
    tile: Tile
    number: int                  # 1-based among printed pages
    label: str                   # text shown as the page's own name
    neighbors: dict              # 'left'|'right'|'up'|'down' -> label (only printed ones)
    total: int


def _quietest(profile: Sequence[float], res: float, lo: float, hi: float) -> float:
    """Position in [lo, hi] (poster pt) with the least ink; ties go to the largest."""
    i0 = max(0, int(math.ceil(lo / res)))
    i1 = min(len(profile) - 1, int(math.floor(hi / res)))
    if i1 < i0:
        return hi
    best_i, best_v = i1, profile[i1]
    for i in range(i1, i0 - 1, -1):
        if profile[i] < best_v - 1e-12:
            best_i, best_v = i, profile[i]
    return best_i * res


def axis_starts(total: float, frame: float, overlap: float,
                profile: Optional[Sequence[float]] = None, profile_res: float = 1.0,
                slack: float = 0.0) -> list[float]:
    """Start coordinates of the tiles along one axis.

    Each tile spans [start, start + frame]; consecutive tiles share at least `overlap`.
    With an ink `profile` (ink amount per `profile_res` points) and `slack` > 0 the next
    start may move back up to `slack` points (more overlap) to land on empty space, so
    the visible edge of the next sheet doesn't slice through drawing content.
    """
    if frame <= overlap + EPS:
        raise ValueError("frame must be larger than the overlap")
    if total <= frame + EPS:
        return [0.0]
    step = frame - overlap
    starts = [0.0]
    while starts[-1] + frame < total - EPS:
        ideal = starts[-1] + step
        nxt = ideal
        if profile is not None and slack > 0:
            lo = max(ideal - slack, starts[-1] + 1.0)
            nxt = _quietest(profile, profile_res, lo, ideal)
        starts.append(nxt)
    return starts


def axis_sizes(starts: Sequence[float], frame: float, overlap: float, total: float) -> list[float]:
    """Length each sheet prints along one axis.

    * overlap > 0: every sheet prints the full frame (sheets repeat `overlap` of the image);
    * overlap == 0 ("butt join"): a sheet prints exactly up to where the next one starts, so the frames
      are cut lines and the sheets are glued edge to edge with no repeated image.
    The last sheet always stops at the poster edge, so the glued poster has exactly the poster size.
    """
    n = len(starts)
    out = []
    for i, s in enumerate(starts):
        if overlap > EPS and i < n - 1:
            out.append(frame)
        else:
            nxt = starts[i + 1] if i < n - 1 else total
            out.append(min(frame, nxt - s))
    return out


@dataclass
class TileLayout:
    poster_w: float
    poster_h: float
    paper_w: float
    paper_h: float
    margin: float
    header: float
    overlap: float
    sides: tuple = SIDES                        # info edges (see edge_insets)
    xs: list = field(default_factory=list)
    ys: list = field(default_factory=list)
    ws: list = field(default_factory=list)      # printed width of each column
    hs: list = field(default_factory=list)      # printed height of each row

    # ---- frame (page space, y up) -------------------------------------- #
    @property
    def insets(self) -> tuple:
        """(left, bottom, right, top) between paper edge and printable frame."""
        return edge_insets(self.margin, self.header, self.sides)

    @property
    def host(self) -> Optional[str]:
        """Edge that carries the arrow band, or None."""
        return host_side(self.sides)

    @property
    def frame(self) -> tuple[float, float, float, float]:
        """(x0, y0, x1, y1) of the thin frame on the page."""
        l, b, r, t = self.insets
        return (l, b, self.paper_w - r, self.paper_h - t)

    @property
    def frame_w(self) -> float:
        return frame_size(self.paper_w, self.paper_h, self.margin, self.header, self.sides)[0]

    @property
    def frame_h(self) -> float:
        return frame_size(self.paper_w, self.paper_h, self.margin, self.header, self.sides)[1]

    @property
    def cols(self) -> int:
        return len(self.xs)

    @property
    def rows(self) -> int:
        return len(self.ys)

    def tiles(self) -> list[Tile]:
        return [Tile(r, c, x, y, self.ws[c], self.hs[r])
                for r, y in enumerate(self.ys) for c, x in enumerate(self.xs)]

    def tile_frame(self, t: Tile) -> tuple[float, float, float, float]:
        """(x0, y0, x1, y1) of this sheet's frame on the page: anchored at the top-left of the printable area."""
        x0, _y0, _x1, y1 = self.frame
        return (x0, y1 - t.h, x0 + t.w, y1)

    def plan(self, skip: Optional[set] = None, numbering: str = "seq") -> list[PlannedPage]:
        """Printed pages in reading order with their labels and neighbour labels.

        numbering: 'seq' (1, 2, 3 ... among printed pages) or 'rc' (A1, B2 ...).
        Tiles in `skip` (row, col) are not printed and never referenced by arrows.
        """
        skip = skip or set()
        printed = [t for t in self.tiles() if t.key not in skip]
        labels: dict[tuple[int, int], str] = {}
        for i, t in enumerate(printed, 1):
            labels[t.key] = str(i) if numbering == "seq" else f"{row_letters(t.row)}{t.col + 1}"
        out = []
        for i, t in enumerate(printed, 1):
            nb = {}
            for name, (dr, dc) in (("left", (0, -1)), ("right", (0, 1)),
                                   ("up", (-1, 0)), ("down", (1, 0))):
                k = (t.row + dr, t.col + dc)
                if k in labels:
                    nb[name] = labels[k]
            out.append(PlannedPage(t, i, labels[t.key], nb, len(printed)))
        return out


def build_layout(poster_w: float, poster_h: float, paper_w: float, paper_h: float,
                 margin: float, header: float, overlap: float,
                 ink_x: Optional[Sequence[float]] = None,
                 ink_y: Optional[Sequence[float]] = None,
                 ink_res: float = 1.0, smart_slack: float = 0.0,
                 sides: Optional[Sequence[str]] = None) -> TileLayout:
    lay = TileLayout(poster_w, poster_h, paper_w, paper_h, margin, header, overlap, normalize_sides(sides))
    if lay.frame_w <= overlap + EPS or lay.frame_h <= overlap + EPS:
        raise ValueError("margins/header/overlap leave no printable area")
    lay.xs = axis_starts(poster_w, lay.frame_w, overlap, ink_x, ink_res, smart_slack)
    lay.ys = axis_starts(poster_h, lay.frame_h, overlap, ink_y, ink_res, smart_slack)
    lay.ws = axis_sizes(lay.xs, lay.frame_w, overlap, poster_w)
    lay.hs = axis_sizes(lay.ys, lay.frame_h, overlap, poster_h)
    return lay


def best_orientation(poster_w: float, poster_h: float, paper_w: float, paper_h: float,
                     margin: float, header: float, overlap: float,
                     sides: Optional[Sequence[str]] = None) -> bool:
    """True if landscape needs fewer sheets than portrait (ties -> less waste -> portrait)."""
    def count(pw: float, ph: float) -> tuple[int, float]:
        fw, fh = frame_size(pw, ph, margin, header, sides)
        if fw <= overlap + EPS or fh <= overlap + EPS:
            return (10 ** 9, 0.0)
        n = len(axis_starts(poster_w, fw, overlap)) * len(axis_starts(poster_h, fh, overlap))
        return (n, n * fw * fh - poster_w * poster_h)

    p = count(min(paper_w, paper_h), max(paper_w, paper_h))
    ld = count(max(paper_w, paper_h), min(paper_w, paper_h))
    return ld < p
