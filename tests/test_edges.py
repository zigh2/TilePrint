"""Info edges (which sheet edges may carry information) and margin sizes, including no margins at all."""
import itertools

import pypdf
import pypdfium2 as pdfium
import pytest
from PIL import Image

from tileprint import exporter as X
from tileprint import layout as L
from tileprint import overlay as O
from tileprint import paper as P
from tileprint import project as PR
from tileprint import source as S
from tileprint.api import Api
from tileprint.overlay import OverlayOptions

MM = P.PT_PER_MM
ALL = list(L.SIDES)


def _lay(pw=841, ph=1189, margin=10, header=9, overlap=0, sides=None, paper=(210, 297)):
    return L.build_layout(pw * MM, ph * MM, paper[0] * MM, paper[1] * MM, margin * MM, header * MM, overlap * MM, sides=sides)


def _mm(vals):
    return [round(v / MM, 6) for v in vals]


# ----------------------------------------------------------------- geometry
def test_default_is_all_four_edges_and_matches_the_classic_layout():
    assert PR.Settings().info_sides == ALL
    assert _mm(L.edge_insets(10 * MM, 9 * MM)) == [10, 10, 10, 19]          # left, bottom, right, top
    lay = _lay()
    assert (lay.frame_w, lay.frame_h) == pytest.approx((190 * MM, 268 * MM))


def test_top_only_frees_the_other_three_edges():
    lay = _lay(sides=["top"])
    assert _mm(lay.insets) == [0, 0, 0, 19]
    assert lay.frame == pytest.approx((0, 0, 210 * MM, (297 - 19) * MM))
    assert lay.frame_w == pytest.approx(210 * MM) and lay.frame_h == pytest.approx(278 * MM)
    assert len(_lay(420, 594, sides=["top"]).tiles()) < len(_lay(420, 594).tiles())


def test_no_margin_at_all():
    lay = _lay(margin=0, sides=["top"])
    assert _mm(lay.insets) == [0, 0, 0, 9]                                  # only the arrow band remains
    assert lay.frame_h == pytest.approx(288 * MM)
    bare = _lay(margin=0, header=0, sides=[])
    assert bare.frame == pytest.approx((0, 0, 210 * MM, 297 * MM)) and bare.host is None


@pytest.mark.parametrize("sides,host", [
    (ALL, "top"), (["bottom", "left", "right"], "bottom"), (["left", "right"], "left"),
    (["right"], "right"), ([], None), (["top", "left"], "top"),
])
def test_host_edge_priority(sides, host):
    assert L.host_side(sides) == host
    ins = dict(zip(("left", "bottom", "right", "top"), L.edge_insets(10 * MM, 9 * MM, sides)))
    for s in L.SIDES:
        want = 0 if s not in sides else 10 * MM + (9 * MM if s == host else 0)
        assert ins[s] == pytest.approx(want)


def test_normalize_sides_ignores_junk_and_orders():
    assert L.normalize_sides(["left", "top", "nope", "left"]) == ("top", "left")
    assert L.normalize_sides(None) == L.SIDES and L.normalize_sides([]) == ()


def test_best_orientation_uses_the_edges():
    # a wide poster stays landscape-friendly whatever the edges are; the call must accept them
    assert L.best_orientation(1189 * MM, 300 * MM, 210 * MM, 297 * MM, 10 * MM, 9 * MM, 0, ["top"]) is True
    assert L.best_orientation(300 * MM, 1189 * MM, 210 * MM, 297 * MM, 0, 9 * MM, 0, ["top"]) is False


def test_header_alone_can_make_the_layout_impossible():
    with pytest.raises(ValueError):
        L.build_layout(1000, 1000, 100, 100, 0, 120, 0, sides=["top"])
    L.build_layout(1000, 1000, 100, 100, 40, 40, 0, sides=[])             # no edges: nothing reserved


@pytest.mark.parametrize("sides", [ALL, ["top"], ["right"], ["left", "bottom"], []])
@pytest.mark.parametrize("margin", [0, 4, 10])
def test_sheets_abut_and_cover_the_poster_once(sides, margin):
    lay = _lay(841, 594, margin=margin, sides=sides)
    for starts, sizes, total in ((lay.xs, lay.ws, lay.poster_w), (lay.ys, lay.hs, lay.poster_h)):
        for i in range(len(starts) - 1):
            assert starts[i] + sizes[i] == pytest.approx(starts[i + 1], abs=1e-9)
        assert sum(sizes) == pytest.approx(total, abs=1e-6)
    assert all(t.w <= lay.frame_w + 1e-9 and t.h <= lay.frame_h + 1e-9 for t in lay.tiles())


# ----------------------------------------------------------------- settings / api
def test_old_projects_without_info_sides_load_with_all_edges():
    s = PR.Settings.from_dict({"margin": 20.0})
    assert s.info_sides == ALL
    assert PR.Settings.from_dict({"info_sides": ["left", "bogus"]}).info_sides == ["left"]
    assert PR.Settings.from_dict({"info_sides": "top"}).info_sides == ALL     # wrong type: fall back


def test_api_validates_info_sides(vector_pdf):
    api = Api(language="en")
    assert api.open_path(vector_pdf)["ok"]
    st = api.update({"poster_preset": "A2", "info_sides": ["bottom", "nope", "top"]})
    assert st["settings"]["info_sides"] == ["top", "bottom"]
    assert st["job"]["host"] == "top" and st["job"]["sides"] == ["top", "bottom"]
    assert st["job"]["insets"][0] == 0 and st["job"]["insets"][3] > 0
    assert api.update({"info_sides": "top"})["settings"]["info_sides"] == ["top", "bottom"]   # junk ignored
    st = api.update({"info_sides": [], "margin": 0})
    assert st["job"]["host"] is None and st["job"]["frame"][0] == pytest.approx(st["job"]["paper"][0])
    assert api.undo()["settings"]["info_sides"] == ["top", "bottom"]


def test_top_only_and_no_margin_save_sheets(vector_pdf):
    src = S.load_source(vector_pdf)
    base = PR.build_job(src, PR.Settings(poster_preset="A1", paper="A4", skip_blank=False))
    top = PR.build_job(src, PR.Settings(poster_preset="A1", paper="A4", skip_blank=False, info_sides=["top"]))
    lean = PR.build_job(src, PR.Settings(poster_preset="A1", paper="A4", skip_blank=False, info_sides=["top"], margin=0))
    n = lambda j: j.layout.rows * j.layout.cols
    assert n(lean) <= n(top) < n(base)


# ----------------------------------------------------------------- drawing
class _Rec:
    def __init__(self):
        self.calls = []

    def rect(self, *a, **k):
        self.calls.append(("rect",) + a)

    def line(self, *a):
        self.calls.append(("line",) + a)

    def setLineCap(self, v):
        pass


def test_frame_is_not_drawn_on_the_paper_edge():
    c = _Rec()
    O._frame_lines(c, 10, 10, 100, 200, 120, 220)              # room all around: one closed rectangle
    assert [k[0] for k in c.calls] == ["rect"]
    c = _Rec()
    O._frame_lines(c, 0, 0, 120, 200, 120, 220)                # left, right and bottom on the paper edge
    assert c.calls == [("line", 0, 200, 120, 200)]             # only the top line remains
    c = _Rec()
    O._frame_lines(c, 0, 0, 90, 200, 120, 220)                 # narrow last sheet: its right edge is a real cut
    assert ("line", 90, 0, 90, 200) in c.calls and len(c.calls) == 2


def _export(vector_pdf, tmp_path, **kw):
    src = S.load_source(vector_pdf)
    s = PR.Settings(poster_preset="A2", paper="A4", paper_orient="portrait", skip_blank=False, language="en", **kw)
    job = PR.build_job(src, s)
    out = tmp_path / "t.pdf"
    X.export_tiled(src, str(out), job.layout, job.placement, job.overlay, job.skip)
    return job, out


@pytest.mark.parametrize("sides", [ALL, ["top"], ["bottom"], ["left"], ["right"], ["left", "right"], []])
@pytest.mark.parametrize("margin", [0, 5, 10])
@pytest.mark.parametrize("overlap", [0, 8])
def test_every_edge_combination_exports(vector_pdf, tmp_path, sides, margin, overlap):
    job, out = _export(vector_pdf, tmp_path, info_sides=sides, margin=margin * MM, overlap=overlap * MM)
    reader = pypdf.PdfReader(str(out))
    plan = job.layout.plan(job.skip, "seq")
    assert len(reader.pages) == len(plan)
    if job.layout.host:                                         # the page number is on the sheet (text of the band)
        mid = reader.pages[len(plan) // 2].extract_text()
        assert str(len(plan) // 2 + 1) in mid and f"{len(plan)}" in mid


@pytest.mark.parametrize("sides", [["top"], ["bottom"], ["left"], ["right"]])
def test_arrow_band_stays_inside_the_paper_and_clear_of_the_content(vector_pdf, tmp_path, sides):
    job, out = _export(vector_pdf, tmp_path, info_sides=sides, margin=0)
    doc = pdfium.PdfDocument(str(out))
    lay = job.layout
    idx = len(lay.tiles()) // 2
    img = doc[idx].render(scale=2).to_pil().convert("L")
    t = lay.tiles()[idx]
    x0, y0, x1, y1 = lay.tile_frame(t)
    H = lay.paper_h
    # the band strip beside the frame must hold some ink (arrows / number) but sit entirely outside the frame
    if lay.host == "top":
        box = (0, 0, img.width, int((H - y1) * 2) - 2)
    elif lay.host == "bottom":
        box = (0, int((H - y0) * 2) + 2, img.width, img.height)
    elif lay.host == "left":
        box = (0, 0, int(x0 * 2) - 2, img.height)
    else:
        box = (int(x1 * 2) + 2, 0, img.width, img.height)
    strip = img.crop(box)
    assert min(strip.getdata()) < 100, "band should contain dark glyphs"


def test_glued_sheets_cover_the_poster_with_top_only_and_no_margin(vector_pdf, tmp_path):
    """The headline use case: only the top carries information, no margins: sheets still tile the poster exactly."""
    src = S.load_source(vector_pdf)
    s = PR.Settings(poster_preset="A3", paper="A4", paper_orient="portrait", skip_blank=False, info_sides=["top"], margin=0)
    job = PR.build_job(src, s)
    lay = job.layout
    out = tmp_path / "tiles.pdf"
    X.export_tiled(src, str(out), lay, job.placement, OverlayOptions(crop_marks=False, overlap_guides=False, footer=False, scale_bar=False), job.skip)
    full = tmp_path / "full.pdf"
    X.export_fullsize(src, str(full), job.poster_w, job.poster_h, job.placement)
    ref = pdfium.PdfDocument(str(full))[0].render(scale=1).to_pil().convert("L")
    canvas = Image.new("L", ref.size, 128)
    doc = pdfium.PdfDocument(str(out))
    for i, t in enumerate(lay.tiles()):
        x0, y0, x1, y1 = lay.tile_frame(t)
        page = doc[i].render(scale=1).to_pil().convert("L")
        box = (round(x0), round(lay.paper_h - y1) + 1, round(x1), round(lay.paper_h - y0))
        canvas.paste(page.crop(box), (round(t.x), round(t.y) + 1))
    px_c, px_r = list(canvas.getdata()), list(ref.getdata())
    diff = sum(1 for a, b in zip(px_c, px_r) if a != 128 and abs(a - b) > 80)
    grey = sum(1 for a in px_c if a == 128)
    assert diff / len(px_r) < 0.01
    assert grey / len(px_r) < 0.03
