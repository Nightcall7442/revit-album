# -*- coding: utf-8 -*-
"""Album builder: sheet registry, scaffolding (frame, header, stamp), viewports, layout, rendering, export."""
import math
import os
import shutil

from PIL import Image

from . import gfx as S
from . import model as M
from .placer import Occ

BRONZE = (168, 132, 82)
COL_X = 303.0                                # stamp B sheets: right column over the bottom strip
COL_TOP = 258.0
COL_BOTTOM = 5.0 + S.STAMP_B_H + 4.0
PLAN_AREA = (22.0, 40.0, 300.0, 262.0)
# stamp A sheets (plans): the right column of 90 mm holds tables, legend, notes and the title block at its foot
COL_A_X = 415.2 - S.STAMP_A_W                 # tables run from line to line of the column (reference album)
COL_A_W = S.STAMP_A_W
COL_A_TOP = 292.0
COL_A_BOTTOM = 5.0 + S.STAMP_A_H + 3.0
PLAN_AREA_A = (24.0, 9.0, COL_A_X - 6.0, 277.0)   # x0, y0, x1, y1 on the sheet for plan viewports
SCALES = (25, 30, 40, 50, 75, 100)        # the largest that fits: a small flat is not drawn at 1:50 in a corner
HEALABLE = ("LINE_THROUGH_TEXT", "TEXT_ON_WALL", "TEXT_OVERLAP")

SHEET_TITLES = {
    "cover": "Титульный лист", "letter": "Обращение к заказчику", "general": "Общие данные", "measured": "Обмерный план",
    "sections": "Узлы и сечения", "summary_moldings": "Сводная ведомость молдингов",
    "partitions": "План монтажа перегородок", "furniture": "План расстановки мебели", "floors": "План полов",
    "ceilings": "План потолков", "lighting": "План освещения. Привязки",
    "lighting_marks": "План освещения. Маркировка", "lighting_schedule": "Ведомость светильников",
    "switches": "План выключателей и групп", "sockets": "План розеток и электровыводов",
    "plumbing": "План сантехники", "finishes": "План отделки стен", "openings": "Ведомость заполнения проёмов",
    "windows": "Окна и витражи", "items": "Мебель индивидуального изготовления",
    "elev_key": "План обозначения развёрток", "contents": "Оглавление", "plinths": "План плинтусов", "heating": "План отопления",
    "cornices": "План карнизов", "furniture_dims": "План мебели с размерами. Ведомость дверей",
    "el_fittings": "Ведомость электрофурнитуры", "el_outputs": "План электровыводов",
}
DEFAULT_ORDER = ["cover", "contents", "general", "sections", "measured", "partitions", "finishes", "finishes_3d", "floors", "plinths", "heating",
                 "ceilings", "cornices", "furniture", "furniture_dims", "furniture_3d", "lighting_marks", "lighting_schedule",
                 "lighting", "switches", "sockets", "el_fittings", "el_outputs",
                 "plumbing", "elev_key", "elevations", "items", "visuals",
                 "summary_finishes", "summary_doors", "summary_electric", "summary_moldings", "summary_glass"]   # order of the reference album


GAP = 5.0                                    # between the blocks of a column


class Column:
    """Right-hand column of a plan sheet: stacks legend / tables / notes top-down and reports overflow."""

    def __init__(self, album, psp, x=None, top=None, bottom=None, width=None, spill=None):
        cx, ct, cb, cw = album.col_geom() if hasattr(album, "col_geom") else (COL_X, COL_TOP, COL_BOTTOM, 109.0)
        x = cx if x is None else x
        top = ct if top is None else top
        bottom = cb if bottom is None else bottom
        width = cw if width is None else width
        self.a, self.psp, self.x, self.y, self.bottom, self.w = album, psp, x, top, bottom, width
        self._pending = []                       # legends wait for the schedules (column order of the reference)
        self.defer = getattr(album, "cur_kind", "B") == "A"
        if hasattr(album, "_cols"):
            album._cols.append(self)
        # where the column continues when it is full: free space beside the plan viewport (x, top, width, bottom)
        self.spill = list(spill) if spill is not None else album.spill_regions()

    def _fit(self, need_at):
        """need_at(width) -> height; moves to the next free region while the current one is too short."""
        while self.y - need_at(self.w) < self.bottom and self.spill:
            self.x, self.y, self.w, self.bottom = self.spill.pop(0)

    def flush(self):
        """Draw the legends held back: column order is schedules -> «Условные обозначения» -> «Примечание»."""
        pend, self._pending, self.defer = self._pending, [], False
        for name, args, kw in pend:
            getattr(self, name)(*args, **kw)

    def pending_height(self):
        """Height of the legends held back for flush() (they go under the schedules)."""
        hh = 0.0
        for name, args, kw in self._pending:
            if name == "legend":
                hh += S.legend_height(args[0], kw.get("title"), self.w - 18.0, kw.get("rh", 6.0)) + GAP
        return hh

    def legend(self, items, title="Условные обозначения:", rh=6.0):
        if self.defer:
            self._pending.append(("legend", (items,), dict(title=title, rh=rh)))
            return
        w1 = 18.0
        self.y = S.legend(self.psp, self.x, self.y, items, title=title, w1=w1, w2=self.w - w1, rh=rh) - GAP
        self._check()

    def legend_table(self, items, header, widths, title="Условные обозначения:", rh=6.0, h=2.0, aligns=None):
        """Legend + specification in one table: items = [(draw_fn | None, [cells...])]."""
        if self.defer:
            self._pending.append(("legend_table", (items, header, widths), dict(title=title, rh=rh, h=h, aligns=aligns)))
            return
        sc = self.w / float(sum(widths))
        wc = [w * sc for w in widths]
        rows = [[""] + list(cells) for fn, cells in items]
        geo = []
        if title and title.endswith(":"):      # a heading over the table, not its title row
            self.y = S.heading(self.psp, self.x, self.y, title)
            title = None
        bottom = S.table(self.psp, self.x, self.y, wc, header, rows, h=h, row_h=rh, head_h=5.5, aligns=aligns, title=title,
                         out_rows=geo)
        for (fn, _), (top, hh) in zip(items, geo):
            if fn is not None:
                fn(self.psp, self.x + wc[0] / 2.0, top - hh / 2.0)
        self.y = bottom - GAP
        self._check()

    def table(self, widths, header, rows, title=None, h=1.6, aligns=None, total=None, head_h=5.5, zebra=False,
              allow_band=True, reserve=0.0):
        """A table in the column; when it does not fit, its lettering goes down to 1.9 mm before it moves on.
        `reserve` - height to keep free under it (the notes that follow); the table moves out sooner instead."""
        keep, keep_b = S.TABLE_MIN_H, self.bottom
        reserve += self.pending_height()
        self.bottom += reserve
        try:
            sc = self.w / float(sum(widths))
            while S.TABLE_MIN_H > 1.9 + 1e-6 and self.y - S.table_height([w * sc for w in widths], header, rows, h, head_h,
                                                                           title, total=total) < self.bottom:
                S.TABLE_MIN_H = round(S.TABLE_MIN_H - 0.1, 2)
            return self._table(widths, header, rows, title, h, aligns, total, head_h, zebra, allow_band)
        finally:
            S.TABLE_MIN_H = keep
            if self.bottom == keep_b + reserve:      # (still the same region: give the reserve back)
                self.bottom = keep_b

    def _table(self, widths, header, rows, title=None, h=1.6, aligns=None, total=None, head_h=5.5, zebra=False,
               allow_band=True):
        def need_at(wd):
            return S.table_height([w * wd / float(sum(widths)) for w in widths], header, rows, h, head_h, title, total=total)
        sc = self.w / float(sum(widths))
        widths_c = [w * sc for w in widths]
        need = need_at(self.w)
        whole = any(y - need_at(w) >= b for x, y, w, b in [(self.x, self.y, self.w, self.bottom)] + list(self.spill))
        if self.y - need < self.bottom and not whole and not (allow_band and self.a.band_free(need)) and len(rows) > 1 \
                and self._split_table(widths, header, rows, title, h, aligns, total, head_h, zebra):
            return
        if self.y - need < self.bottom and not (allow_band and self.a.band_free(need)):
            self._fit(need_at)
            sc = self.w / float(sum(widths))
            widths_c = [w * sc for w in widths]
            need = need_at(self.w)
        if self.y - need < self.bottom and allow_band and self.a.band_free(need):
            bx, by, bw = self.a.take_band(need)
            sc2 = bw / float(sum(widths))
            S.table(self.psp, bx, by, [w * sc2 for w in widths], header, rows, h=h, aligns=aligns, title=title,
                    total=total, head_h=head_h, zebra=zebra)
            return
        self.y = S.table(self.psp, self.x, self.y, widths_c, header, rows, h=h, aligns=aligns, title=title, total=total,
                         head_h=head_h, zebra=zebra) - GAP
        self._check()

    def _split_table(self, widths, header, rows, title, h, aligns, total, head_h, zebra):
        """A table taller than any free region: its rows run on through the regions left to right (the free strip
        beside the plan, then the column), the header repeated - never into the title block (L-109)."""
        regions = sorted([(self.x, self.y, self.w, self.bottom)] + list(self.spill), key=lambda r: r[0])

        def height(part, wd, ttl, tot):
            return S.table_height([w * wd / float(sum(widths)) for w in widths], header, part, h, head_h, ttl, total=tot)
        plan, rest, first = [], list(rows), True
        for x, y, w, bottom in regions:
            if not rest:
                break
            ttl = title if first else ((title + " (продолжение)") if title else None)
            n = 0
            while n < len(rest) and y - height(rest[:n + 1], w, ttl, total if n + 1 == len(rest) else None) >= bottom:
                n += 1
            if n == 0:
                continue
            plan.append(((x, y, w, bottom), rest[:n], ttl, total if n == len(rest) else None))
            rest = rest[n:]
            first = False
        if rest:
            return False                               # does not fit anyway: the overflow check reports it
        for (x, y, w, bottom), part, ttl, tot in plan:
            sc = w / float(sum(widths))
            yb = S.table(self.psp, x, y, [c * sc for c in widths], header, part, h=h, aligns=aligns, title=ttl,
                         total=tot, head_h=head_h, zebra=zebra) - GAP
        last = plan[-1][0]
        used = [r for r, *_ in plan]
        self.x, self.w, self.bottom = last[0], last[2], last[3]
        self.y = yb
        self.spill = [r for r in regions if r not in used and r[0] > last[0]]
        self._check()
        return True

    def notes(self, lines, title="Примечание:"):
        self.flush()
        if not lines:
            return

        hn = S.NOTE_H                        # a long note in a short column: smaller lettering first (down to 1.6)
        while hn > 1.6 + 1e-6 and self.y - S.notes_height(lines, self.w - 1, hn) < self.bottom:
            hn = round(hn - 0.1, 2)

        def need_at(wd):                     # the same wrapping S.notes does: the estimate is the drawing
            return S.notes_height(lines, wd - 1, hn)
        self._fit(need_at)
        m = S.notes(self.psp, self.x, self.y, lines, self.w - 1, h=hn, title=title)
        self.y -= need_at(self.w) + 2.0
        self._check(gap=2.0)

    def _check(self, gap=GAP):
        if self.y + gap < self.bottom - 0.5:     # (the gap left under the last block is not content)
            self.a.issues.append(dict(code="COLUMN_OVERFLOW", level="error", sheet=self.a.cur_title,
                                      msg="правая колонка не помещается (низ %.0f мм)" % self.y))


class Album:
    def __init__(self, P, out_dir, sheets=None):
        self.P = P
        self.out_dir = out_dir
        os.makedirs(out_dir, exist_ok=True)
        S.ensure_fonts()
        self.doc = S.new_doc()
        self.msp = self.doc.modelspace()
        self.doc.filename = os.path.join(out_dir, "album.dxf")
        self.issues = []
        self.layouts = {}
        self.cur_title = ""
        meta = P.meta
        import datetime
        self.info = dict(object=meta.get("object", "Дизайн-проект интерьера"), place=meta.get("place", ""),
                         stage=meta.get("stage", "Дизайн-проект"), date="", studio=meta.get("studio", ""),
                         project=meta.get("project", ""), client=meta.get("client", ""),
                         designer=meta.get("designer", ""), designer_contact=meta.get("designer_contact", ""),
                         printed=meta.get("printed") or datetime.datetime.now().strftime("%d.%m.%Y %H:%M"))
        self.cur_kind = "B"
        self._cols = []
        logo = meta.get("logo") or os.path.join(S.ASSETS, "logo_w.png")
        if not os.path.isabs(logo):
            logo = os.path.join(P.base_dir, logo)
        self.logo_def = self._image("logo.png", logo)
        self.sheet_keys = sheets or P.d.get("sheets") or DEFAULT_ORDER
        self.plan_k, self.plan_win, self.plan_xy = self._plan_layout()
        self.sheets = []        # (no, key, title, scale, builder, arg)
        self._blocks = {}       # offset -> (block, sheet title)
        self._vps = []          # (offset, model window, sheet title)
        self._plan_sheets()

    # ------------------------------------------------------------------ assets
    def _image(self, name, src):
        dst = os.path.join(self.out_dir, name)
        if os.path.abspath(src) != os.path.abspath(dst):
            shutil.copy(src, dst)
        sz = Image.open(dst).size
        return self.doc.add_image_def(filename=name, size_in_pixel=sz)

    def image(self, name, src):
        return self._image(name, src)

    # ------------------------------------------------------------------ layout
    def _plan_layout(self):
        x0, y0, x1, y1 = self.P.bounds
        has_axes = bool(self.P.grid.get("x")) and not self.P.grid.get("auto")
        ml = 1900 if has_axes else 1300
        mb = 2250 if has_axes else 1700
        mr, mt = 720, 880
        if self.P.grid.get("auto"):                # dimensioned in clear inside the rooms: no outer chains
            ml, mb, mr, mt = 650, 650, 650, 650
        elif "measured" in self.sheet_keys:        # the measured plan is dimensioned on all four sides
            from . import dims as DM
            mr = max(mr, 450 + (DM.side_rows(self.P, "R") - 1) * 400 + 270)
            mt = max(mt, 450 + (DM.side_rows(self.P, "T") - 1) * 400 + 270)
        ax0, ay0, ax1, ay1 = PLAN_AREA_A
        for k in SCALES:
            w = (x1 - x0) / k + (ml + mr) / 50.0
            h = (y1 - y0) / k + (mb + mt) / 50.0
            if w <= ax1 - ax0 and h <= ay1 - ay0:
                break
        win = (x0 - ml * k / 50.0, y0 - mb * k / 50.0, x1 + mr * k / 50.0, y1 + mt * k / 50.0)
        w = (win[2] - win[0]) / k
        h = (win[3] - win[1]) / k
        xy = (ax0, ay0 + max(0.0, (ay1 - ay0 - h) / 2.0) + 6.0)
        if xy[1] + h > ay1:
            xy = (ax0, ay1 - h)
        return k, win, xy

    def _plan_sheets(self):
        P = self.P
        from . import sheets_plans as SP
        from . import sheets_misc as SM
        from . import sheets_details as SD
        from . import sheets_more as SX
        from . import sheets_light as SL
        reg = {
            "cover": (SM.cover, None), "letter": (SM.letter, None), "general": (SM.general, None),
            "measured": (SP.measured, "1:%d" % self.plan_k), "partitions": (SP.partitions, "1:%d" % self.plan_k),
            "furniture": (SP.furniture, "1:%d" % self.plan_k), "floors": (SP.floors, "1:%d" % self.plan_k),
            "ceilings": (SP.ceilings, "1:%d" % self.plan_k), "lighting": (SP.lighting_bind, "1:%d" % self.plan_k),
            "lighting_marks": (SL.lighting_marks, "1:%d" % self.plan_k), "lighting_schedule": (SL.lighting_schedule, None),
            "switches": (SP.lighting_switch, "1:%d" % self.plan_k),
            "sockets": (SP.sockets, "1:%d" % self.plan_k), "plumbing": (SP.plumbing, "1:%d" % self.plan_k),
            "finishes": (SP.finishes, "1:%d" % self.plan_k),
            "elev_key": (SP.elev_key, "1:%d" % self.plan_k),
            "plinths": (SX.plinths, "1:%d" % self.plan_k), "heating": (SX.heating, "1:%d" % self.plan_k),
            "cornices": (SX.cornices, "1:%d" % self.plan_k), "furniture_dims": (SX.furniture_dims, "1:%d" % self.plan_k),
            "el_fittings": (SX.el_fittings, None), "el_outputs": (SX.el_outputs, "1:%d" % self.plan_k),
            "openings": (SD.openings_schedule, "1:%d" % SD.openings_k(P)),
            "windows": (SD.windows_sheet, "1:%d, 1:10" % SD.windows_k(P)),
        }
        # reference album: the title sheet is sheet 0, «Листов» - the number of the last sheet
        self.base = 0 if (self.sheet_keys[:1] == ["cover"] and "contents" in self.sheet_keys) else 1
        n = self.base - 1
        for key in self.sheet_keys:
            if key == "elevations":
                for title, scale, fn, arg in SD.elevation_sheets(self):
                    n += 1
                    self.sheets.append((n, key, title, scale, fn, arg))
                continue
            if key in ("summary_finishes", "summary_doors", "summary_electric", "summary_glass"):
                from . import sheets_summary as SU
                if SU.has_data(self, key):
                    n += 1
                    self.sheets.append((n, key, SU.TITLES[key], None, SU.summary_sheet, key))
                continue
            if key == "visuals":
                from . import visuals as VI
                for title, scale, fn, arg in VI.sheets(self):
                    n += 1
                    self.sheets.append((n, key, title, scale, fn, arg))
                continue
            if key == "summary_moldings":
                from . import moldings as ML
                if ML.has_data(self):
                    n += 1
                    self.sheets.append((n, key, SHEET_TITLES[key], None, ML.summary_sheet, None))
                continue
            if key == "sections":
                from . import sheets_nodes as SN
                if SN.has_data(self):
                    n += 1
                    self.sheets.append((n, key, SHEET_TITLES[key], "1:5, 1:%d" % SN.LEVELS_K, SN.nodes_sections, None))
                continue
            if key == "contents":
                from . import sheets_summary as SU
                n += 1
                self.sheets.append((n, key, SHEET_TITLES[key], None, SU.contents, None))
                continue
            if key in ("finishes_3d", "furniture_3d"):
                from . import sheets_3d as S3
                if S3.has_data(self, key):
                    for title, scale, fn, arg in S3.sheets(self, key):
                        n += 1
                        self.sheets.append((n, key, title, scale, fn, arg))
                continue
            if key == "items":
                from . import sheets_items as SI
                for title, scale, fn, arg in SI.item_sheets(self):
                    n += 1
                    self.sheets.append((n, key, title, scale, fn, arg))
                continue
            if key not in reg:
                continue
            if not SP.has_data(self, key) or not SM.has_data(self, key) or not SX.has_data(self, key):
                continue
            # one «План освещения» (fixtures with marks, switches and control lines, the schedule in the corner)
            # instead of the marking + schedule + switch sheets (studio review); «separate» - the reference album
            if not hasattr(self, "_light_one"):     # (one plan only when its column holds it - else the reference's)
                self._light_one = (P.meta.get("lighting_sheets") or "combined") != "separate" and \
                    "lighting_marks" in self.sheet_keys and SP.lighting_plan_fits(self)
            combined = self._light_one
            if combined and key in ("lighting_schedule", "switches"):
                continue
            fn, scale = reg[key]
            n += 1
            ttl = SHEET_TITLES[key]
            if combined and key == "lighting_marks":
                fn, ttl = SP.lighting_plan, "План освещения"
            if key == "general" and "contents" in self.sheet_keys:     # reference album: the explanatory note
                ttl = "Пояснительная записка"
                fn = SM.explanatory_sheet
            if key == "sockets" and "el_outputs" in self.sheet_keys and SX.has_data(self, "el_outputs"):
                ttl = "План розеток"
            self.sheets.append((n, key, ttl, scale, fn, None))
        self.total = n
        self.count = n - self.base + 1

    def sheet_no(self, key):
        for no, k, *_ in self.sheets:
            if k == key:
                return no
        return None

    # ------------------------------------------------------------------ scaffolding
    def col_geom(self):
        """(x, top, bottom, width) of the right column of the current sheet."""
        if self.cur_kind == "A":
            return COL_A_X, COL_A_TOP, COL_A_BOTTOM, COL_A_W
        return COL_X, COL_TOP, COL_BOTTOM, 109.0

    def make_sheet(self, no, title, scale, subtitle=None, header=True, stamp=True, kind="B"):
        """kind «A» - the title block heads the right column (plans); «B» - a strip along the bottom (sheets whose
        drawings take the whole width)."""
        self.cur_title = "%02d %s" % (no, title)
        self.cur_kind = kind
        self._band_used = 1e9                   # the band under a plan exists on plan sheets only (plan_sheet)
        name = self.cur_title.replace(".", "").replace(":", "")[:60]
        psp = self.doc.layouts.new(name)
        psp.page_setup(size=(420, 297), margins=(0, 0, 0, 0), units="mm")
        right = (COL_A_X - 4.0) if kind == "A" else 412.0
        if getattr(self, "warning", None):     # not checked against the scene: every sheet says so (L-100)
            S.text(psp, self.warning, (right, 290.0), 2.5, "TOP_RIGHT", "SD_Штамп", rgb=(190, 30, 40))
        if stamp:
            S.frame(psp, self.info)
            (S.stamp_a if kind == "A" else S.stamp_b)(psp, self.logo_def, no, self.total, title, scale, self.info)
        if header:
            if kind == "A":
                S.view_title(psp, 26.0, 284.5, title, scale)
            else:
                S.view_title(psp, 26.0, 282.0, title, None)
                if subtitle:
                    x = 26.0 + S.tw(title, 3.5) + 6.0
                    sub, hs = S._fit_text(subtitle, 2.5, 410.0 - x)
                    S.text(psp, sub, (x, 282.0), hs, "BOTTOM_LEFT", "SD_Текст", rgb=(110, 110, 110))
        self.layouts[no] = psp
        return psp

    def model_block(self, no, sub=0):
        name = "SD_%02d_%d" % (no, sub)
        blk = self.doc.blocks.new(name)
        off = (no * 60000.0 + sub * 18000.0, 0.0 if sub == 0 else -40000.0)
        self.msp.add_blockref(name, off)
        self._blocks[off] = (blk, self.cur_title)
        from . import placer
        placer.CUR_BLOCK = off
        return blk, off

    def vp(self, psp, off, window, xy, k):
        x0, y0, x1, y1 = window
        w, h = (x1 - x0) / k, (y1 - y0) / k
        rect = (xy[0], xy[1], xy[0] + w, xy[1] + h)
        self._vps.append((off, window, self.cur_title, rect, k))
        S.viewport(psp, xy[0] + w / 2.0, xy[1] + h / 2.0, w, h, (off[0] + (x0 + x1) / 2.0, off[1] + (y0 + y1) / 2.0), k)
        return rect

    def spill_regions(self):
        """Free space between the plan viewport of the current sheet and the right column (a tall narrow plan
        leaves it empty): where the column continues before it would run into the title block."""
        vps = [v for v in self._vps if v[2] == getattr(self, "cur_title", None)]
        if not vps:
            return []
        r = vps[0][3]
        cx, ct, cb, _ = self.col_geom()
        x = r[2] + 8.0
        w = cx - 8.0 - x
        return [(x, ct, w, cb if self.cur_kind == "B" else 9.0)] if w >= 80.0 else []

    def band_free(self, need):
        """Free band under the plan viewport, left of the title block."""
        top = self.plan_xy[1] - 3.0 - self._band_used
        return top - need >= (9.0 if self.cur_kind == "A" else 36.0) and self._band_used == 0.0

    def take_band(self, need):
        top = self.plan_xy[1] - 3.0
        self._band_used = need
        return 24.0, top - (5.0 if True else 0.0), 158.0

    def plan_sheet(self, no, title, scale, subtitle):
        psp = self.make_sheet(no, title, scale, subtitle, kind="A")
        self._band_used = 0.0
        blk, off = self.model_block(no)
        self.vp(psp, off, self.plan_win, self.plan_xy, self.plan_k)
        occ = Occ()
        from shapely.geometry import box as _box
        occ.bounds = _box(*self.plan_win).buffer(-0.6 * self.plan_k)
        return psp, blk, occ

    def title_note(self, psp, x, y, title, note, h=3.4, hn=2.4):
        S.text(psp, title, (x, y), h, "BOTTOM_LEFT", bold=True)
        if note:
            S.text(psp, note, (x + S.tw(title, h, True) + 3.0, y), hn, "BOTTOM_LEFT", rgb=(120, 120, 120))

    def note_lines(self, key, default):
        """The sheet's notes + the draftsman's notes of responsibility (responsibility.py: who checks what on site)
        + the project's additions; a list in project.json notes.<key> replaces them all."""
        from . import responsibility as RS
        o = self.P.notes.get(key)
        if o is not None and not isinstance(o, dict):
            return list(o)
        add = list(o.get("add", [])) if isinstance(o, dict) else []
        return list(default) + add + [x for x in RS.lines(key, self.P.meta) if x not in default and x not in add]

    # ------------------------------------------------------------------ build / output
    def build(self, heal=True):
        """Draw every sheet. heal: a sheet whose QA finds a line through a text is drawn again with those lines as
        obstacles for the labels (learnt from its own check, up to 2 rounds; the better version is kept)."""
        self.healed = {}
        for sheet in self.sheets:
            self._draw(sheet)
            if heal and sheet[1] not in ("cover", "letter"):
                self._heal(sheet)
        return self

    def _draw(self, sheet, hints=None):
        from . import placer
        no, key, title, scale, fn, arg = sheet
        placer.HINTS = hints or {}
        try:
            if arg is None:
                fn(self, no, title, scale)
            else:
                fn(self, no, title, scale, arg)
            for c in self._cols:                 # a column without notes still shows its legend
                c.flush()
            self._cols = []
            placer.flush_all()
        finally:
            placer.HINTS = {}
            placer.CUR_BLOCK = None

    def _sheet_qa(self, no):
        from . import qa
        lay = self.layouts[no]
        issues, _ = qa.check_layout(self.doc, lay, True)
        title = self._title_of(no)
        issues += [i for i in self.check_clipping() if i.get("sheet") == title]
        return issues

    @staticmethod
    def _score(issues):
        return sum(1000 if i["level"] == "error" else 1 for i in issues)

    def _heal(self, sheet, rounds=2):
        no = sheet[0]
        issues = self._sheet_qa(no)
        if not any(i["code"] in HEALABLE for i in issues):
            return
        best = (self._score(issues), {}, issues)
        hints = {}
        for _ in range(rounds):
            new = self._hints(no, issues)
            if not new:
                break
            for off, gs in new.items():
                hints.setdefault(off, []).extend(gs)
            self._drop_sheet(no)
            self._draw(sheet, {k_: list(v) for k_, v in hints.items()})
            issues = self._sheet_qa(no)
            sc = self._score(issues)
            if sc < best[0]:
                best = (sc, {k_: list(v) for k_, v in hints.items()}, issues)
            if not any(i["code"] in HEALABLE for i in issues):
                break
        if self._score(issues) != best[0]:          # the last round was not the best one: draw the best again
            self._drop_sheet(no)
            self._draw(sheet, best[1])
        self.healed[no] = dict(score=best[0], hints=sum(len(v) for v in best[1].values()))

    def _hints(self, no, issues):
        """Lines crossing texts, walls under texts, texts on texts (paper mm) -> obstacles in the coordinates of the
        block shown in that viewport (the text then takes another place on the next drawing)."""
        from shapely.geometry import LineString, Point, box as _box
        title = self._title_of(no)
        vps = [v for v in self._vps if v[2] == title]
        out = {}
        for i in issues:
            if i["code"] in ("TEXT_ON_WALL", "TEXT_OVERLAP") and i.get("bbox"):
                x0, y0, x1, y1 = i["bbox"]
                m = ((x0 + x1) / 2.0, (y0 + y1) / 2.0)
                for off, win, t, rect, k in vps:
                    if rect[0] <= m[0] <= rect[2] and rect[1] <= m[1] <= rect[3]:
                        loc = _box(win[0] + (x0 - rect[0]) * k, win[1] + (y0 - rect[1]) * k,
                                   win[0] + (x1 - rect[0]) * k, win[1] + (y1 - rect[1]) * k)
                        out.setdefault(off, []).append(loc)
                        break
                continue
            if i["code"] != "LINE_THROUGH_TEXT":
                continue
            for cs in i.get("cross", []):
                ln = LineString(cs)
                m = ln.interpolate(0.5, normalized=True)
                for off, win, t, rect, k in vps:
                    if rect[0] <= m.x <= rect[2] and rect[1] <= m.y <= rect[3]:
                        loc = LineString([(win[0] + (x - rect[0]) * k, win[1] + (y - rect[1]) * k) for x, y in cs])
                        out.setdefault(off, []).append(loc.buffer(1.2 * k))   # wide: the text moves off the line, not along it
                        break
        return out

    def _title_of(self, no):
        for n, key, title, scale, fn, arg in self.sheets:
            if n == no:
                return "%02d %s" % (no, title)
        return None

    def _drop_sheet(self, no):
        """Remove a drawn sheet (layout, its model blocks, viewport records, build issues) to draw it again."""
        title = self._title_of(no)
        psp = self.layouts.pop(no)
        self.doc.layouts.delete(psp.name)
        for off, (blk, t) in list(self._blocks.items()):
            if t != title:
                continue
            for e in list(self.msp.query("INSERT")):
                if e.dxf.name == blk.name:
                    self.msp.delete_entity(e)
            self.doc.blocks.delete_block(blk.name, safe=False)
            del self._blocks[off]
        self._vps = [v for v in self._vps if v[2] != title]
        self.issues = [i for i in self.issues if i.get("sheet") != title]

    def check_clipping(self, tol=2.0):
        """Every entity of a sheet block must lie completely inside one of the viewports showing that block:
        a dimension, label or symbol cut by the viewport edge is an error (CONTENT_CLIPPED)."""
        from ezdxf import bbox
        wins = {}
        for off, w, t, *_ in self._vps:
            wins.setdefault(off, []).append(w)
        out = []
        for off, (blk, title) in self._blocks.items():
            ws = wins.get(off, [])
            bad = []
            for e in blk:
                if e.dxftype() not in ("TEXT", "MTEXT", "DIMENSION") and e.dxf.layer not in ("SD_Текст", "SD_Размеры"):
                    continue            # drawing geometry may be cropped by the view on purpose (enlarged plans)
                try:
                    bb = bbox.extents([e], fast=False)
                except Exception:
                    continue
                if not bb.has_data:
                    continue
                (ax, ay, _), (bx, by, _) = bb.extmin, bb.extmax
                if not any(ax >= w[0] - tol and ay >= w[1] - tol and bx <= w[2] + tol and by <= w[3] + tol for w in ws):
                    bad.append((e.dxftype(), (ax + bx) / 2.0, (ay + by) / 2.0))
            if bad:
                kinds = {}
                for t, x, y in bad:
                    kinds[t] = kinds.get(t, 0) + 1
                x, y = bad[0][1], bad[0][2]
                out.append(dict(code="CONTENT_CLIPPED", level="error", sheet=title,
                                msg="%s: %d надписей/размеров выходят за видовой экран (%s), напр. у точки (%.0f, %.0f)" % (
                                    title, len(bad), ", ".join("%s×%d" % kv for kv in kinds.items()), x, y)))
        return out

    def save_dxf(self, path):
        self.doc.saveas(path)

    def render_pdf(self, pdf_path, png_dir=None, dpi=110, nos=None):
        import pymupdf
        from ezdxf.addons.drawing import Frontend, RenderContext, layout, config
        from ezdxf.addons.drawing import pymupdf as pmb
        from ezdxf.math import BoundingBox2d
        cfg = config.Configuration(lineweight_policy=config.LineweightPolicy.ABSOLUTE,
                                   background_policy=config.BackgroundPolicy.WHITE,
                                   image_policy=config.ImagePolicy.DISPLAY)
        out = pymupdf.open()
        BB = BoundingBox2d([(0, 0), (420, 297)])
        page = layout.Page(420, 297, layout.Units.mm, margins=layout.Margins.all(0))
        for no in sorted(self.layouts):
            if nos and no not in nos:
                continue
            psp = self.layouts[no]
            ctx = RenderContext(self.doc)
            ctx.set_current_layout(psp)
            be = pmb.PyMuPdfBackend()
            Frontend(ctx, be, config=cfg).draw_layout(psp, finalize=True)
            b = be.get_pdf_bytes(page, settings=layout.Settings(fit_page=True, output_layers=False), render_box=BB)
            src = pymupdf.open("pdf", b)
            out.insert_pdf(src)
            if png_dir:
                os.makedirs(png_dir, exist_ok=True)
                src[0].get_pixmap(dpi=dpi).save(os.path.join(png_dir, "s%02d.png" % no))
        out.save(pdf_path, garbage=3, deflate=True)
        return pdf_path


def build(project_path, out_dir, sheets=None, warning=None):
    """warning: a red line on every sheet (the album is not checked against its 3ds Max scene - not for issue)."""
    P = M.load(project_path)
    A = Album(P, out_dir, sheets)
    A.warning = warning
    A.build()
    return A
