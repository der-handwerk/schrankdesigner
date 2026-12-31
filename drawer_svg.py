"""
drawer_svg.py - SVG drawings for drawer objects (rollout step 3 after the
cup hinge pilot and the cabinet overview, see the plan "SVG instead of
TechDraw").

Uses the same real edge projection as cabinet_svg.py (shape_projection.py).
Simpler than cabinet_svg.py: the drawer has (unlike a door) its OWN
document object - `obj.Shape`/its sub shapes can be projected directly, no
sub shape extraction from a foreign compound needed (unlike doors).

Two kinds of drawing (like the removed TechDrawBuilder drawer and single
part drawings):
  - overview: 3 views (front/side/top), outer sizes.
  - single parts: side/front/back wall (built-in) or front piece/side/back
    piece (inner) - one view each with groove/finger joint dimensions.
    Sub shape order from drawer_builder:
      built-in: [side_l, side_r, front, back, bottom]
      inner:    [front_piece, side_l, side_r, back_piece, bottom]
    The groove/finger profile shows by itself with the real projection (no
    rebuilding of the geometry) - only the DIMENSIONS (which value at which
    edge) must still be given explicitly, same formulas as in the TechDraw
    original.
"""

import os

import FreeCAD

from svg_builder import SvgPage, auto_scale_fit, auto_scale_fit3, scale_str, project_dir, svg_dir, workshop_title_block
from shape_projection import project_view
import i18n

_tr = i18n.translator("drawer_svg")

_MARGIN_L, _MARGIN_R, _MARGIN_T, _MARGIN_B = 25.0, 15.0, 12.0, 50.0
_DIM_L = 20.0
_GAP = 24.0
# for single parts: a generous margin, because groove/finger dimension
# chains stick out up to d3 (28 mm) past the contour (stacking pattern).
_PART_DIM_L = 50.0


def _choose_page3(W, H, D):
    """Chooses A4 landscape or portrait for the 3-view overview: tries both
    orientations, takes the one with the larger scale."""
    best = None
    for pw, ph in ((297.0, 210.0), (210.0, 297.0)):
        s = auto_scale_fit3(W, H, D, _MARGIN_L + _DIM_L, _MARGIN_R, _MARGIN_T, _MARGIN_B, _GAP,
                            page_w=pw, page_h=ph)
        if best is None or s > best[0]:
            best = (s, pw, ph)
    return best[1], best[2], best[0]


def _choose_page1(w_model, h_model):
    """Chooses A4 landscape or portrait for a single part drawing (1 view)."""
    best = None
    for pw, ph in ((297.0, 210.0), (210.0, 297.0)):
        avail_w = pw - _MARGIN_L - _MARGIN_R - 90
        avail_h = ph - _MARGIN_T - _MARGIN_B - 40
        s = auto_scale_fit(w_model, h_model, avail_w, avail_h)
        if best is None or s > best[0]:
            best = (s, pw, ph)
    return best[1], best[2], best[0]


def _draw_projected(v, vis_segs, hid_segs, uc, vc, lbl, name):
    """Visible edges thin and solid (cls="detail" - many construction edges with
    the real projection, full "cut" weight would be too heavy), hidden ones
    dashed (cls="hidden")."""
    for i, (u1, v1, u2, v2) in enumerate(vis_segs):
        v.line(u1 - uc, v1 - vc, u2 - uc, v2 - vc, cls="detail", id=f"{lbl}::{name}::v{i}")
    for i, (u1, v1, u2, v2) in enumerate(hid_segs):
        v.line(u1 - uc, v1 - vc, u2 - uc, v2 - vc, cls="hidden", id=f"{lbl}::{name}::h{i}")


def create_drawer_svg(obj, open_=False, folder=None, keep_svg=True):
    """Makes the overview + single part drawings for obj (drawer object)
    and the HTML page with all of them, like the cabinet
    (cabinet_svg.create_cabinet_svg: folder, keep_svg, return value)."""
    if obj.Shape is None or obj.Shape.isNull():
        FreeCAD.Console.PrintWarning(_tr("[DrawerSVG] {0}: no shape.").format(obj.Label) + "\n")
        return []

    import cabinet_svg
    import shutil
    import tempfile
    folder = folder or project_dir(obj.Document)
    os.makedirs(folder, exist_ok=True)
    out_dir = svg_dir(folder, obj.Label) if keep_svg else tempfile.mkdtemp(prefix="sd_svg_")
    os.makedirs(out_dir, exist_ok=True)
    lbl = obj.Label.replace(" ", "_")

    parts = _parts_list(obj)
    sheet_total = 1 + len(parts)

    paths = [_overview_svg(obj, out_dir, lbl, 1, sheet_total)]

    for i, part in enumerate(parts):
        p = _part_svg(obj, out_dir, lbl, part, 2 + i, sheet_total)
        if p:
            paths.append(p)

    html = None
    try:
        html = cabinet_svg.html_write(obj, [(p, "part") for p in paths], cabinet_svg.html_path(obj, folder))
    except Exception as e:
        FreeCAD.Console.PrintWarning(_tr("[DrawerSVG] HTML: {0}").format(e) + "\n")
    if not keep_svg:
        shutil.rmtree(out_dir, ignore_errors=True)
        paths = [html] if html else []

    if paths and open_:
        try:
            import open_with_system
            open_with_system.open_(html or paths[0])
        except Exception as e:
            FreeCAD.Console.PrintWarning(_tr("[DrawerSVG] Open browser: {0}").format(e) + "\n")

    return paths


def _overview_svg(obj, out_dir, lbl, sheet_nr, sheet_total):
    shape = obj.Shape

    vis_f, hid_f, (fu0, fu1, fv0, fv1) = project_view(shape, "front")
    vis_s, hid_s, (su0, su1, sv0, sv1) = project_view(shape, "side")
    vis_t, hid_t, (tu0, tu1, tv0, tv1) = project_view(shape, "top")

    W = fu1 - fu0
    H = fv1 - fv0
    D = su1 - su0

    SideThickness = float(obj.SideThickness)
    BottomThickness = float(obj.BottomThickness)
    DrawerKind = obj.DrawerKind

    nl = getattr(obj, "RunnerNominalLength", 0)
    series = getattr(obj, "ActroSeries", "none")
    if nl and nl > 0 and series != "none":
        series_short = series
        extension_info = f"Actro 5D {series_short} NL {nl}mm"
    else:
        extension_info = _tr("Depth by hand")

    page_w, page_h, s = _choose_page3(W, H, D)

    fw, fh = W * s, H * s
    sw = D * s
    tw, th = W * s, D * s

    x_top = _MARGIN_L + _DIM_L + tw / 2
    y_top = _MARGIN_B + th / 2
    x_front = _MARGIN_L + _DIM_L + fw / 2
    y_front = _MARGIN_B + th + _GAP + fh / 2
    x_side = _MARGIN_L + _DIM_L + fw + _GAP + sw / 2
    y_side = y_front

    page = SvgPage(page_w, page_h, title=_tr("Drawer overview – {0}").format(obj.Label))
    page.sheet_frame()

    v_front = page.view(x_front, y_front, s)
    v_side = page.view(x_side, y_side, s)
    v_top = page.view(x_top, y_top, s)

    _draw_projected(v_front, vis_f, hid_f, (fu0 + fu1) / 2, (fv0 + fv1) / 2, lbl, "front")
    _draw_projected(v_side, vis_s, hid_s, (su0 + su1) / 2, (sv0 + sv1) / 2, lbl, "side")
    _draw_projected(v_top, vis_t, hid_t, (tu0 + tu1) / 2, (tv0 + tv1) / 2, lbl, "top")

    d1 = 8.0
    v_front.dim_x(-W / 2, W / 2, -H / 2, W, -d1, id=f"{lbl}::dim::width")
    v_front.dim_y(-H / 2, H / 2, -W / 2, H, -d1, id=f"{lbl}::dim::height")
    v_side.dim_x(-D / 2, D / 2, -H / 2, D, -d1, id=f"{lbl}::dim::depth")
    v_top.dim_x(-W / 2, W / 2, -D / 2, W, -d1, id=f"{lbl}::dim::width-top")
    v_top.dim_y(-D / 2, D / 2, W / 2, D, d1, id=f"{lbl}::dim::depth-top")

    page.text(_MARGIN_L, 26.0,
              _tr("{0}  |  Wall thickness {1:.0f} mm  |  Bottom {2:.0f} mm  |  {3}").format(DrawerKind, SideThickness, BottomThickness, extension_info)
              ,
              size=3.0, anchor="start", cls="label")
    workshop_title_block(page, obj.Label, _tr("Drawer overview"), s, sheet_nr, sheet_total, page_w=page_w)

    path = os.path.join(out_dir, f"Drawer_{lbl}.svg")
    page.save(path)
    FreeCAD.Console.PrintMessage(_tr("[DrawerSVG] '{0}' created  |  scale {1}").format(path, scale_str(s)) + "\n")
    return path


def _parts_list(obj):
    """Returns per part a dict with everything _part_svg needs - values/formulas
    ported 1:1 from the TechDraw single part drawing. The sub shape index
    refers to obj.Shape.SubShapes."""
    H = float(obj.Height)
    T = float(obj.SideThickness)
    BT = float(obj.BottomThickness)
    BH = float(obj.BottomHeight)
    ZT = float(obj.FingerPitch)

    try:
        sub = list(obj.Shape.SubShapes)
    except Exception:
        sub = []
    if not sub:
        return []

    parts = []
    if obj.DrawerKind == "drawer":
        Z1_eff = BH + BT
        if 0 < len(sub):
            parts.append(dict(name=_tr("Side"), slug="side", idx=0, view="side", zt=ZT,
                              groove_from_bottom=BH, groove_height=BT, finger_joints_from_bottom=None,
                              groove_right=False, groove_top_right=True, finger_joints_height=None,
                              finger_joints_chain_z1=None,
                              extra_info=_tr("Wall thickness {0:.0f} mm").format(T)))
        if 2 < len(sub):
            # finger chain from local Z=0 (= global Z1_eff) in even ZT steps (no
            # special first piece - that is already in Z1_eff, see
            # drawer_builder._finger_joints: everything from index 1 is ZT-uniform).
            parts.append(dict(name=_tr("Front/back wall (2×)"), slug="walls", idx=2, view="front", zt=ZT,
                              groove_from_bottom=None, groove_height=None, finger_joints_from_bottom=None,
                              groove_right=False, groove_top_right=False, finger_joints_height=None,
                              finger_joints_chain_z1=ZT,
                              extra_info=_tr("Built in from Z {0:.0f} mm  |  wall thickness {1:.0f} mm").format(Z1_eff, T)))
    else:  # inner
        side_z = 15.0
        Z1 = float(obj.FirstFinger)
        z_back = BH + BT
        if 0 < len(sub):
            parts.append(dict(name=_tr("Front piece"), slug="front_piece", idx=0, view="front", zt=ZT,
                              groove_from_bottom=BH, groove_height=BT, finger_joints_from_bottom=None,
                              groove_right=True, groove_top_right=False, finger_joints_height=None,
                              finger_joints_chain_z1=Z1,
                              extra_info=_tr("Wall thickness {0:.0f} mm").format(T)))
        if 1 < len(sub):
            parts.append(dict(name=_tr("Side"), slug="side", idx=1, view="side", zt=ZT,
                              groove_from_bottom=max(0.0, BH - side_z), groove_height=BT,
                              finger_joints_from_bottom=(max(0.0, Z1 - side_z) if Z1 > side_z else None),
                              groove_right=False, groove_top_right=True, finger_joints_height=None,
                              finger_joints_chain_z1=None,
                              extra_info=_tr("Overhang bottom {0:.0f} mm  |  wall thickness {1:.0f} mm").format(side_z, T)))
        if 3 < len(sub):
            parts.append(dict(name=_tr("Back piece"), slug="back_piece", idx=3, view="front", zt=ZT,
                              groove_from_bottom=None, groove_height=None, finger_joints_from_bottom=None,
                              groove_right=False, groove_top_right=False, finger_joints_height=None,
                              finger_joints_chain_z1=ZT,
                              extra_info=_tr("Mounting bottom Z {0:.0f} mm  |  wall thickness {1:.0f} mm").format(z_back, T)))
    return parts


def _finger_joints_chain(H_part, ZT, Z1_local):
    """List of the finger transitions from the part's own bottom edge (0),
    ported from drawer_builder._finger_joints() (global there, local here,
    relative to the part - see the caller for how Z1_local is derived per
    part)."""
    pos = [0.0]
    y = Z1_local
    while y + ZT <= H_part + 1e-6:
        pos.append(round(y, 2))
        y += ZT
    if abs(pos[-1] - H_part) > 1e-6:
        pos.append(round(H_part, 2))
    return pos


def _part_svg(obj, out_dir, lbl, part, sheet_nr, sheet_total):
    sub = list(obj.Shape.SubShapes)
    if part["idx"] >= len(sub):
        FreeCAD.Console.PrintWarning(_tr("[DrawerSVG] Sub-shape {0} not available.").format(part["idx"]) + "\n")
        return None
    part_shape = sub[part["idx"]]

    vis, hid, (u0, u1, v0, v1) = project_view(part_shape, part["view"])
    W_part, H_part = u1 - u0, v1 - v0
    hw, hh = W_part / 2, H_part / 2
    uc, vc = (u0 + u1) / 2, (v0 + v1) / 2

    page_w, page_h, s = _choose_page1(W_part, H_part)
    cx = _MARGIN_L + _PART_DIM_L + hw * s
    cy = _MARGIN_B + 20.0 + hh * s

    page_lbl = f"{part['slug']}_{lbl}"
    page = SvgPage(page_w, page_h, title=_tr("Drawer {0} – {1}").format(part["name"], obj.Label))
    page.sheet_frame()
    v = page.view(cx, cy, s)

    _draw_projected(v, vis, hid, uc, vc, lbl, page_lbl)

    d1 = 8.0
    v.dim_x(-hw, hw, -hh, W_part, -d1, id=f"{lbl}::{page_lbl}::dim::width")
    v.dim_y(-hh, hh, -hw, H_part, -d1, id=f"{lbl}::{page_lbl}::dim::height")

    _dim_groove_finger_joints(v, hw, hh, part["groove_from_bottom"], part["groove_height"], part["finger_joints_from_bottom"],
                    part["groove_right"], part["groove_top_right"], part["finger_joints_height"],
                    f"{lbl}::{page_lbl}")

    if part["finger_joints_chain_z1"] is not None:
        # Running dimension chain instead of a single value - shows every finger
        # transition (tick always, number only where there is room), after user
        # feedback ("put the dimension chains of the single finger joints in properly").
        # Default (no groove on this side): chain on the right, close distance d1
        # (like the outer B/H dimensions) - otherwise it looks floating (user
        # feedback: "sieht immer noch schlecht aus, nur weiter weg"). With
        # groove_right the groove bottom/width already sit on the right at d2/d3 ->
        # the chain then goes left; the outer height dimension already lies there
        # at d1 (v.dim_y(..., -hw, H_part, -d1) above), so one step further out at
        # d2 there instead of on top of it.
        if part["groove_right"]:
            x_chain, offset_chain = -hw, -18.0
        else:
            x_chain, offset_chain = hw, d1
        positions = _finger_joints_chain(H_part, part["zt"], part["finger_joints_chain_z1"])
        v.dim_running(positions, x_chain, offset_chain, id_prefix=f"{lbl}::{page_lbl}::finger_chain")

    page.text(_MARGIN_L, 26.0,
              _tr("W×H {0:.0f}×{1:.0f} mm  |  {2}").format(W_part, H_part, part["extra_info"]),
              size=2.8, anchor="start", cls="label")
    workshop_title_block(page, obj.Label, _tr("Drawer {0}").format(part["name"]), s, sheet_nr, sheet_total,
                          page_w=page_w)

    path = os.path.join(out_dir, f"Drawer_{page_lbl}.svg")
    page.save(path)
    FreeCAD.Console.PrintMessage(_tr("[DrawerSVG] '{0}' created  |  scale {1}").format(path, scale_str(s)) + "\n")
    return path


def _dim_groove_finger_joints(v, hw, hh, groove_from_bottom, groove_height, finger_joints_from_bottom,
                    groove_right, groove_top_right, finger_joints_height, part_id):
    """Groove/finger dimension chains - formulas ported 1:1 from the TechDraw
    part page (lines ~278-333 there), only on svg_builder primitives instead
    of TechDraw dimension objects. Stacked distances d1 (outer size, already
    drawn)/d2/d3, like the original - groove AND finger start never lie on the
    same side at exactly the same distance (checked through the call
    parameters of the single parts), so no risk of collision."""
    d2, d3 = 18.0, 28.0

    if groove_from_bottom is not None and groove_height is not None:
        y_nb = -hh + groove_from_bottom
        y_nt = y_nb + groove_height
        if groove_right:
            v.dim_y(-hh, y_nb, hw, groove_from_bottom, d2, id=f"{part_id}::groove-uk")
            v.dim_y(y_nb, y_nt, hw, groove_height, d3, id=f"{part_id}::groove-width")
        else:
            v.dim_y(-hh, y_nb, -hw, groove_from_bottom, -d2, id=f"{part_id}::groove-uk")
        if groove_top_right:
            groove_top = groove_from_bottom + groove_height
            v.dim_y(-hh, y_nt, hw, groove_top, d2, id=f"{part_id}::groove-ok")

    if finger_joints_from_bottom is not None and finger_joints_from_bottom > 0:
        col = -d3 if (groove_from_bottom is not None and not groove_right) else -d2
        v.dim_y(-hh, -hh + finger_joints_from_bottom, -hw, finger_joints_from_bottom, col,
                id=f"{part_id}::finger_start")

    if finger_joints_height is not None and finger_joints_height > 0:
        z0 = finger_joints_from_bottom if finger_joints_from_bottom is not None else 0.0
        v.dim_y(-hh + z0, -hh + z0 + finger_joints_height, hw, finger_joints_height, d2,
                id=f"{part_id}::finger_height")
