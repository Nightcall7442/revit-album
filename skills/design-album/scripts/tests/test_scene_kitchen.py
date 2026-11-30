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
