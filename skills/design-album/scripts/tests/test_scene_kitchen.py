"""zal kitchenn: openings cut in a wall's mesh, kitchen modules, skirting rings, open floor splines, mixed scripts."""
import numpy as np


def test_holes_cut_in_one_wall_become_openings():
    """Box006: one 400 mm wall over 5.6 m with a door (0-2100) and a window (900-2600) cut by Edit Poly."""
    from importers import max_scene as S
    y = [4050, 4578, 5778, 6578, 8078, 9650]
    segs = [[22862, 4050, 23262, 4050], [22862, 9650, 23262, 9650]]
    for a, b in ((4050, 4578), (5778, 6578), (8078, 9650)):
        segs += [[22862, a, 22862, b], [23262, a, 23262, b]]
    segs += [[22862, 5778, 23262, 5778]]                      # one reveal modelled, the others open
    along_x, gaps = S.plan_gaps(segs)
    assert along_x is False and [(round(a), round(b)) for a, b in gaps] == [(4578, 5778), (6578, 8078)]
    assert S.plan_parts(segs) is None                       # still one wall (L-112)
    # a wall 0..4000 high with a hole 900..2600 at s 6578..8078
    v, f = [], []

    def quad(s0, s1, z0, z1):
        i = len(v)
        v.extend([[23262, s0, z0], [23262, s1, z0], [23262, s1, z1], [23262, s0, z1]])
        f.extend([[i, i + 1, i + 2], [i, i + 2, i + 3]])
    quad(6000, 9000, 0, 900)
    quad(6000, 9000, 2600, 4000)
    quad(6000, 6578, 900, 2600)
    quad(8078, 9000, 900, 2600)
    h = S.hole_height(np.array(v, float), f, False, 7300.0, 0.0, 4000.0)
    assert (round(h[0]), round(h[1])) == (900, 2600)


def test_kitchen_modules_by_height():
    from importers.scene_draft import _kitchen_kind
    from shapely.geometry import box
    wall = box(0, 5800, 6000, 6200)
    k = lambda r, z0, z1: _kitchen_kind(dict(rect=r, z0=z0, z1=z1), wall)
    assert k((200, 5165, 800, 5790), 100, 874) == ("kitchen_base", "Кухня, нижние модули")
    assert k((1570, 3560, 3715, 4580), 0, 900) == ("kitchen_base", "Кухонный остров")
    assert k((4485, 5170, 5750, 5790), 0, 3046)[1] == "Шкаф-колонна"
    assert k((200, 4221, 4477, 5791), 0, 100) == (None, None)      # the plinth under the units
    assert k((200, 5165, 800, 5790), 1500, 3048) == (None, None)   # wall units


def test_skirting_ring_has_little_top_area():
    from importers.scene_items import _top_area
    v, f = [], []
    for x0, y0, x1, y1 in ((0, 0, 5600, 20), (0, 5580, 5600, 5600), (0, 0, 20, 5600), (5580, 0, 5600, 5600)):
        i = len(v)
        v.extend([[x0, y0, 130], [x1, y0, 130], [x1, y1, 130], [x0, y1, 130]])
        f.extend([[i, i + 1, i + 2], [i, i + 2, i + 3]])
    assert _top_area(np.array(v, float), f) < 0.3 * 5600 * 5600


def test_open_floor_spline_is_closed_like_floorgenerator():
    from importers.scene_surfaces import _faces_of_lines
    lines = [{"p": [[27546, 9649], [27546, 8422], [24488, 8422], [24488, 8071], [22807, 8071], [22807, 4049],
                    [29262, 4049], [29262, 9649]], "closed": False}]
    assert abs(sum(g.area for g in _faces_of_lines(lines)) / 1e6 - 29.74) < 0.05


def test_cyrillic_look_alike_in_a_latin_name():
    from sdalbum import typo
    assert typo.fix("Бра настенное CENTIАNA Glass") == "Бра настенное CENTIANA Glass"
    assert typo.fix("Кухня ВЕКА") == "Кухня ВЕКА"


def test_catalogue_light_names():
    from importers.scene_draft import LIGHT_NAME
    assert all(LIGHT_NAME.search(n) for n in ("dsi_piurpiano032", "St_Luce_Tuore_SL1592", "CENTIАNA Base001"))
    assert not LIGHT_NAME.search("kitchen_Neoclassic282_046")
    from importers.scene_draft import RENDER_LIGHT
    assert RENDER_LIGHT.search("VRayLight001") and RENDER_LIGHT.search("CoronaLight012")      # render helpers
    assert not RENDER_LIGHT.search("St_Luce_Tuore_SL1592")


# ------------------------------------------------------------------ studio review of the zal kitchenn album
def test_copies_of_a_square_chair_get_their_turn():
    """Six chairs round a table faced one way: the bounding box of a square chair cannot tell its turn."""
    import types
    from importers.scene_items import _match_place
    base = np.array([[-250, -250, 0], [250, -250, 0], [250, 250, 0], [-250, 250, 0], [-250, 200, 800], [250, 200, 800],
                     [0, 230, 400]], float)                    # a back on the +y side makes it asymmetric
    part = lambda v: types.SimpleNamespace(v=v)

    def unit(deg, c):
        a = np.radians(deg)
        R = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
        p = part(base @ R.T + [c[0], c[1], 0])
        return types.SimpleNamespace(parts=[p], body=[p])
    proto = (unit(0, (0, 0)), [base.copy()])
    for deg in (0, 90, 180, 270):
        x, y, a = _match_place(proto, unit(deg, (3000, 1500)))
        assert a == deg and abs(x - 3000) < 2 and abs(y - 1500) < 2


def test_scene_triangles_are_cut_at_the_walls_cut():
    from sdalbum.iso3d import clip_below
    t = np.array([[[0, 0, 0], [1000, 0, 0], [0, 0, 3000]], [[0, 0, 2000], [1, 0, 2000], [0, 1, 2500]]], float)
    r = clip_below(t, 1450.0)
    assert len(r) == 2 and r[:, :, 2].max() <= 1450.0 + 1e-6      # the high one gone, the tall one cut


def test_every_sheet_note_passes_the_checks_on():
    from sdalbum import responsibility as RS
    assert RS.COMMON in RS.lines("floors") and RS.PER["floors"] in RS.lines("floors")
    assert RS.lines("anything") == [RS.COMMON]
    assert RS.lines("floors", {"responsibility_notes": False}) == []


def test_lighting_plan_is_one_sheet_with_the_schedule(tmp_path):
    import os
    from sdalbum import album, model
    ex = os.path.join(os.path.dirname(__file__), "..", "..", "examples")
    keys = ["lighting_marks", "lighting_schedule", "lighting", "switches", "sockets"]
    A = album.Album(model.load(os.path.join(ex, "studio-minimal", "project.json")), str(tmp_path), keys)
    assert [t for _, _, t, *_ in A.sheets][:2] == ["План освещения", "План освещения. Привязки"]
    P = model.load(os.path.join(ex, "studio-minimal", "project.json"))
    P.meta["lighting_sheets"] = "separate"
    assert len(album.Album(P, str(tmp_path / "s"), keys).sheets) == 5
    # 11 types of fixtures and 9 switches do not fit one column: the separate sheets stay
    U = album.Album(model.load(os.path.join(ex, "urgench-apartment", "project.json")), str(tmp_path / "u"), keys)
    assert len(U.sheets) == 5


def test_an_oak_floor_of_the_model_is_boards_not_tiles():
    """zal kitchenn: the FloorGenerator floor «111_222_toppas_topaz_Nugat» (oak textures, 1000×120) was named
    «Плитка керамическая «111»»."""
    from sdalbum.surfaces import _is_wood, _wood_label
    z = dict(material="111_222_toppas_topaz_Nugat 11D1-1", tex_kind="wood", label="", name="Rectangle2059399552")
    assert _is_wood(z) and _wood_label(z) == "Инженерная доска / паркет"
    assert not _is_wood(dict(material="Marble_Calacatta Warm Gold", tex_kind="tile"))


def test_scene_is_clipped_to_the_rooms_viewport_clipping():
    """Studio review: a door leaf in its opening / a pane in the wall poked through the cut walls of the 3D view."""
    from shapely.geometry import box
    from sdalbum.iso3d import clip_to_rooms
    room = box(0, 0, 5600, 5600)
    t = np.array([[[100, 100, 0], [500, 100, 0], [100, 500, 0]],          # inside: kept
                  [[5700, 100, 0], [5900, 100, 0], [5700, 300, 2000]],     # in the wall: gone
                  [[5000, 100, 0], [6000, 100, 0], [5000, 100, 1000]]], float)   # across the face: cut at it
    r = clip_to_rooms(t, room)
    assert r[:, :, 0].max() <= 5600 + 5 + 1e-6 and len(r) >= 2


def test_feature_lines_are_the_edges_of_a_box_not_its_diagonals():
    from sdalbum.iso3d import feature_lines, _prism_tris
    from shapely.geometry import box
    lines = feature_lines(np.asarray(_prism_tris(box(0, 0, 1000, 600), 0.0, 900.0), float))
    assert len(lines) == 12                                                 # a box: 12 edges, no face diagonals
