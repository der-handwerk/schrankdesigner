"""
model.py - CabinetModel: the editor's view of one cabinet (editor rebuild
step 1b, 2026-11-30).

The model reads the cabinet's properties once, holds what the user changes,
runs the cascade rules and writes back only what changed. Widgets never
talk to the cabinet; they talk to the model.

Rules are plain functions on a dict of values, so they run the same way in
the editor, when a cabinet is made (start_rules) and in unit tests:

    rule(values, ctx) -> {prop: new value}

`values` holds the current values (after the change), `ctx` gives what a
rule needs from outside: settings, the room, the user's own edit.
Each rule lists the properties that trigger it (RULES).
"""
import json

import fields

# worktop values shared by every cabinet under one worktop: the editor
# shows the carrying cabinet's (worktop.carrier); saving writes them to the
# whole group
WORKTOP_SHARED = ("Worktop", "WorktopMake", "WorktopThickness", "WorktopOverhangFront", "WorktopOverhangBack",
                  "WorktopOverhangLeft", "WorktopOverhangRight", "WorktopRoundFront",
                  "WorktopRoundCorners", "WorktopRadius")

# parts whose thickness follows CabinetThickness until set by hand
PART_THICKNESS = ("LeftSideThickness", "RightSideThickness", "TopThickness", "BottomThickness")
HAND_SET = "PartThicknessCustom"      # JSON list of parts set by hand


class Context:
    """What rules need from outside the values. The editor passes the real
    cabinet; tests pass a stub."""

    def __init__(self, obj=None, setting=None, slope_in_room=None, strip_on_slope=None,
                 carrier=None, wall_distance=None):
        self.obj = obj
        self._setting = setting
        self._slope = slope_in_room
        self._strip = strip_on_slope
        self._carrier = carrier
        self._wall_distance = wall_distance
        self.user_edit = None             # the property the user changed, if any
        self.before = None                # all values before that change

    def setting(self, path):
        if self._setting is not None:
            return self._setting(path)
        import settings
        return settings.get(path)

    def slope_in_room(self):
        """The file's room has a sloped ceiling."""
        if self._slope is not None:
            return self._slope()
        import room
        doc = getattr(self.obj, "Document", None)
        return doc is not None and room.has_slope(room.read(doc))

    def source(self, prop):
        """The object prop is read from: the worktop carrier for the shared
        worktop values, else the cabinet."""
        if prop not in WORKTOP_SHARED:
            return self.obj
        if self._carrier is not None:
            return self._carrier() or self.obj
        import worktop
        return (worktop.carrier(self.obj) if self.obj is not None else None) or self.obj

    def wall_distance(self, wall):
        """Distance from the left corner of wall (from 0) at which the
        cabinet stays closest to where it stands now; None: no room."""
        if self._wall_distance is not None:
            return self._wall_distance(wall)
        import room
        import room_placement
        doc = getattr(self.obj, "Document", None)
        r = room.read(doc) if doc is not None else None
        if r is None or not room.present(r) or wall >= room.count(r):
            return None
        try:
            return float(room_placement.distance_from_location(r, wall, self.obj))
        except Exception:
            return None

    def write_worktop(self, obj, values):
        """Worktop values of obj: at a covered cabinet they hold for the
        whole group (step 3, user 2026-11-21: edit at any cabinet). Ticked
        off: only this one without the worktop, left and right of it it
        stays, the same at every cabinet (worktop.take_out_pl, user
        2026-12-15)."""
        if self._carrier is not None:         # tests: no group
            for p, v in values.items():
                setattr(obj, p, v)
            return
        import worktop
        at = bool(values["Worktop"])
        t = worktop.carrier(obj)
        if not at and (t is not None or bool(obj.Worktop)):
            worktop.take_out_pl(obj)
            t = None
        if t is None and bool(obj.Worktop) != at:
            obj.Worktop = at
        if at and t is None and worktop.join_pl(obj):
            return               # stood under another one's worktop: has that one now
        target = t or obj
        value_map = {p: v for p, v in values.items() if p != "Worktop"}
        group = worktop.group(target) if at else [obj]
        for m in group:
            for p, v in value_map.items():
                if not _same(_read(m, p), v):
                    setattr(m, p, v)
            if m is not obj:
                # material, edge band and scribe of the worktop the same at all
                for prop in WORKTOP_ENTRIES:
                    _copy_worktop_entry(obj, m, prop)
        if target is not obj:
            target.touch()
        # round a corner: thickness and front/back overhang the same (L11)
        p = worktop.partner(target) if at else None
        if p is not None:
            for m in worktop.group(p):
                for n in ("WorktopThickness", "WorktopOverhangFront", "WorktopOverhangBack"):
                    if not _same(_read(m, n), value_map[n]):
                        setattr(m, n, value_map[n])

    def strip_on_slope(self):
        """A top filler strip is allowed on the sloped piece of a cut corner."""
        if self._strip is not None:
            return self._strip()
        import fillers
        return self.obj is not None and fillers.strip_on_slope(self.obj)


def _copy_worktop_entry(src, dst, prop):
    """The entries of the worktop and its end panels of JSON prop from one
    cabinet to another (only when they differ)."""
    def lies(obj):
        try:
            d = json.loads(getattr(obj, prop, "") or "{}")
            return d if isinstance(d, dict) else {}
        except (ValueError, TypeError):
            return {}
    a, b = lies(src), lies(dst)
    parts = [p for p in ("worktop", "end_panel_left", "end_panel_right") if a.get(p) != b.get(p)]
    if not parts or not hasattr(dst, prop):
        return
    for p in parts:
        if p in a:
            b[p] = a[p]
        else:
            b.pop(p, None)
    setattr(dst, prop, json.dumps(b, sort_keys=True))


# ── rules ─────────────────────────────────────────────────────────────────

def _hand_set(values):
    try:
        return set(json.loads(values.get(HAND_SET) or "[]"))
    except (ValueError, TypeError):
        return set()


def rule_thickness(values, ctx):
    """CabinetThickness changed: parts that follow it take the new value.
    A part changed by the user is set by hand, unless it equals
    CabinetThickness again (then it follows again)."""
    hand = _hand_set(values)
    general = float(values["CabinetThickness"])
    out = {}
    if ctx.user_edit in PART_THICKNESS:
        if abs(float(values[ctx.user_edit]) - general) < 1e-6:
            hand.discard(ctx.user_edit)
        else:
            hand.add(ctx.user_edit)
    else:
        for p in PART_THICKNESS:
            if p not in hand and abs(float(values[p]) - general) > 1e-6:
                out[p] = general
    text = json.dumps(sorted(hand))
    if text != (values.get(HAND_SET) or "[]"):
        out[HAND_SET] = text
    return out


# back panel inset = thickness + this, per construction (inset: one own
# thickness in from the back, inside the cabinet)
BACK_INSET_EXTRA = {"rebated": 1.0, "grooved": 10.0, "inset": 0.0}


def rule_back_panel(values, ctx):
    """Back panel construction sets its matching defaults (old form
    on_construction_changed, user corrections 2026-08-22)."""
    constr = values["BackPanelConstruction"]
    rw = float(values["BackPanelThickness"])
    reduction = float(ctx.setting("back_panel.cut_back"))
    if constr == "applied":
        return {"BackPanelRebateTop": True, "BackPanelRebateBottom": True, "BackPanelRebateLeft": True, "BackPanelRebateRight": True,
                "BackPanelCutBack": reduction, "BackPanelInset": 0.0}
    if constr not in BACK_INSET_EXTRA:
        return {}
    out = {"BackPanelCutBack": reduction, "BackPanelInset": rw + BACK_INSET_EXTRA[constr]}
    if constr == "rebated":
        out["BackPanelRebateDepth"] = 12.0
    elif constr == "grooved":
        out["BackPanelRebateDepth"] = 6.0
    return out


def rule_back_panel_thickness(values, ctx):
    """New back panel thickness: the inset follows while it still has the
    construction's default for the old thickness (D553). A changed inset
    stays."""
    extra = BACK_INSET_EXTRA.get(values["BackPanelConstruction"])
    old = (ctx.before or {}).get("BackPanelThickness")
    if extra is None or old is None:
        return {}
    if not _same(float(values["BackPanelInset"]), float(old) + extra):
        return {}
    return {"BackPanelInset": float(values["BackPanelThickness"]) + extra}


def rule_worktop(values, ctx):
    """With a worktop no top filler strip (user 2026-11-20), except on the
    sloped piece of a cut corner (2026-11-21). Not with "Bis zur Decke"
    (D304)."""
    on = bool(values["Worktop"]) and not (values["FollowsRoofSlope"] and ctx.slope_in_room())
    if on and values["FillerKindTop"] != "none" and not ctx.strip_on_slope():
        return {"FillerKindTop": "none"}
    return {}


def rule_slope_off(values, ctx):
    """"Bis zur Decke" switched off: the cabinet's own height comes back
    (D289)."""
    own = float(values.get("CustomHeight") or 0)
    if not values["FollowsRoofSlope"] and own > 0 and ctx.user_edit == "FollowsRoofSlope":
        return {"Height": own}
    return {}


def rule_straight_top(values, ctx):
    """A straight top under a slope needs the front filler strip on top
    (D251)."""
    if values["RoofSlopeLid"] == "straight_filler" and values["FollowsRoofSlope"] \
            and values["FillerKindTop"] == "none":
        return {"FillerKindTop": "front_filler"}
    return {}


def rule_inset_door(values, ctx):
    """An inset door has no door setback."""
    if values["DoorPosition"] == "inset" and float(values["DoorSetback"]) != 0:
        return {"DoorSetback": 0.0}
    return {}


def rule_wall_chosen(values, ctx):
    """The user picks a wall: the cabinet stays close to where it stands
    (user 2026-11-19: an old distance put it outside the room), from the
    left, at the wall, front to the room."""
    wall = int(values["RoomWall"] or 0)
    if ctx.user_edit != "RoomWall" or wall <= 0:
        return {}
    dist = ctx.wall_distance(wall - 1)
    if dist is None:
        return {}
    return {"RoomFromRight": False, "RoomDistance": float(round(dist)), "RoomFromWall": 0.0,
            "RoomTurned": False}


HANG_BOTH = "both_edges"


def kitchen_kind(values):
    """"wall" (hangs), else "under" or "high" as chosen (KitchenKind)."""
    if values.get("AttachMounting") == "wall":
        return "wall"
    return "high" if values.get("KitchenKind") == "tall" else "under"


def plinth_height(values):
    typ = values.get("PlinthKind")
    if typ == "plinth_front":
        return float(values.get("PlinthHeight") or 0)
    if typ == "feet":
        return float(values.get("FootHeight") or 0)
    return 0.0


def kitchen_targets(values):
    """What the kitchen sets for this cabinet (point 4, user 2026-12-02,
    K1-K9): {prop: value}, empty when it doesn't follow.
      under: Height = worktop height - plinth - worktop thickness (K2)
      high:  Height = top line - plinth (D568 a)
      wall:  underside = worktop height + gap (absolute, K5); with "Bottom edge
             and top edge" the height reaches the top line (D567 c)."""
    if not values.get("KitchenFollows"):
        return {}
    ah = float(values.get("WorktopHeight") or 0)
    top = float(values.get("KitchenTopEdge") or 0)
    plinth = plinth_height(values)
    kind = kitchen_kind(values)
    # the worktop height is the worktop's top: a base cabinet leaves room for
    # it even when another cabinet carries it
    board = float(values.get("WorktopThickness") or 0) \
        if values.get("Worktop") or kind == "under" else 0.0
    out = {}
    if kind == "wall":
        bottom = ah + float(values.get("KitchenWallGap") or 0)
        out = {"AttachZMode": "absolute", "AttachZOffset": round(bottom, 1)}
        if values.get("KitchenWallMode") == HANG_BOTH:
            out["Height"] = round(top - bottom - plinth - board, 1)
    elif kind == "under":
        out = {"Height": round(ah - plinth - board, 1)}
    else:
        out = {"Height": round(top - plinth - board, 1)}
    if "Height" in out and out["Height"] < 100:      # nonsense values: leave the height
        out.pop("Height")
    return out


def rule_kitchen(values, ctx):
    """The height (and a wall cabinet's underside) follows the kitchen
    (point 4). "Bis zur Decke" under a slope wins (K7)."""
    if values.get("FollowsRoofSlope") and ctx.slope_in_room():
        return {}
    out = {p: v for p, v in kitchen_targets(values).items() if not _same(values.get(p), v)}
    # switched on at a base cabinet: it gets its worktop (user 2026-12-02;
    # without one it keeps the room for it anyway, D570 a)
    if ctx.user_edit == "KitchenFollows" and values.get("KitchenFollows") \
            and kitchen_kind(values) == "under" and not values.get("Worktop"):
        out["Worktop"] = True
    return out


def rule_hang_relative(values, ctx):
    """Choosing a height relative to the neighbour (hang height row, R2
    point 1, user 2026-12-14) ends "Höhe aus der Küche": the kitchen only
    knows the underside above the floor (like the attach dialog)."""
    if ctx.user_edit == "AttachZMode" and values.get("AttachZMode") == "relative" \
            and values.get("KitchenFollows"):
        return {"KitchenFollows": False}
    return {}


# kitchen values that hold for the whole file (D569 b): set at one cabinet,
# every cabinet of the file takes them
KITCHEN_FILE = ("WorktopHeight", "KitchenTopEdge")


def spread_kitchen(obj, written):
    """After obj was written: kitchen values it changed go to every other
    cabinet of its file, with their rules (heights follow). Returns the
    cabinets that changed."""
    new = {p: v for p, v in (written or {}).items() if p in KITCHEN_FILE}
    doc = getattr(obj, "Document", None)
    if not new or doc is None:
        return []
    out = []
    for o in doc.Objects:
        if o is obj or type(getattr(o, "Proxy", None)).__name__ != "CabinetFeature":
            continue
        if not all(hasattr(o, p) for p in new):
            continue
        m = CabinetModel(o)
        if m.apply_settings(new):
            m.write()
            out.append(o)
    return out


KITCHEN_TRIGGERS = ("KitchenFollows", "KitchenKind", "WorktopHeight", "KitchenTopEdge", "KitchenWallGap",
                    "KitchenWallMode", "PlinthKind", "PlinthHeight", "FootHeight", "Worktop",
                    "WorktopThickness", "AttachMounting", "FollowsRoofSlope")


# (rule, properties that trigger it)
RULES = (
    (rule_thickness, ("CabinetThickness",) + PART_THICKNESS),
    (rule_back_panel, ("BackPanelConstruction",)),
    (rule_back_panel_thickness, ("BackPanelThickness",)),
    (rule_worktop, ("Worktop", "FollowsRoofSlope", "FillerKindTop")),
    (rule_slope_off, ("FollowsRoofSlope",)),
    (rule_straight_top, ("RoofSlopeLid",)),
    (rule_inset_door, ("DoorPosition", "DoorSetback")),
    (rule_wall_chosen, ("RoomWall",)),
    (rule_kitchen, KITCHEN_TRIGGERS),
    (rule_hang_relative, ("AttachZMode",)),
)

# rules a new cabinet runs once, so its start values agree with them
START_RULES = (rule_back_panel, rule_inset_door)

# rules the editor applies once on opening (the old form did: a worktop
# clears the top filler strip right away)
OPEN_RULES = (rule_worktop,)


def run_rules(values, changed, ctx, rules=RULES):
    """Run every rule triggered by `changed` until nothing changes more.
    Changes values in place; returns the set of properties the rules set."""
    done = set()
    todo = set(changed)
    for _round in range(10):
        updates = {}
        for rule, triggers in rules:
            if todo & set(triggers):
                for p, v in rule(values, ctx).items():
                    if values.get(p) != v:
                        updates[p] = v
        if not updates:
            return done
        values.update(updates)
        done |= set(updates)
        todo = set(updates)
        ctx.user_edit = None              # what follows is no user edit
    raise RuntimeError(f"cabinet rules don't settle: {sorted(todo)}")


def start_rules(obj, ctx=None):
    """Make a new cabinet's start values agree with the rules."""
    ctx = ctx or Context(obj)
    values = _read_all(obj)
    for rule in START_RULES:
        for p, v in rule(values, ctx).items():
            if values.get(p) != v:
                values[p] = v
                setattr(obj, p, v)


def kitchen_start(obj, ctx=None):
    """A cabinet made with "Neuer Korpus" (after its place in a chain is set):
    its height follows the kitchen right away (K2). Not in start_rules: there
    the cabinet doesn't know yet whether it hangs."""
    ctx = ctx or Context(obj)
    values = _read_all(obj)
    for p, v in rule_kitchen(values, ctx).items():
        setattr(obj, p, v)


# ── entries of JSON values ────────────────────────────────────────────────
# Some properties hold a JSON text with many values (per part and edge).
# One input edits one entry; the codec reads the text into nested dicts
# and writes it back in the form the cabinet expects.

def _cuts_codec():
    import scribe
    return scribe.from_text, scribe.as_text


def _edge_codec():
    import edge_band
    return edge_band.cabinet_from_text, edge_band.cabinet_as_text


def _material_codec():
    import part_material
    return part_material.from_text, part_material.cabinet_as_text


def _part_material_codec():
    import part_material
    return part_material.from_text, part_material.parts_as_text


CODECS = {"Scribes": _cuts_codec, "CabinetEdgeBands": _edge_codec,
          "CabinetMaterials": _material_codec, "PartMaterials": _part_material_codec}


def entry(text, prop, path, default=None):
    """The value at path (a tuple of keys) in prop's JSON text."""
    read, _write = CODECS[prop]()
    node = read(text)
    for key in path:
        if not isinstance(node, dict) or key not in node:
            return default
        node = node[key]
    return node


def with_entry(text, prop, path, value):
    """prop's JSON text with the value at path set (None: removed)."""
    read, write = CODECS[prop]()
    data = read(text)
    node = data
    for key in path[:-1]:
        node = node.setdefault(key, {})
    if value is None:
        node.pop(path[-1], None)
    else:
        node[path[-1]] = value
    return write(data)


# ── model ─────────────────────────────────────────────────────────────────

def _editable(f):
    return not f.read_only and not f.type.startswith(("Link", "XLink"))


def _read(obj, prop):
    v = getattr(obj, prop)
    if hasattr(v, "Value"):
        return float(v.Value)
    if isinstance(v, float):
        return float(v)
    return v


# not in the field table (FreeCAD's own), but edited like a field
NAME = "Label"
# read-only in the property view, but the editor sets them
EDITOR_SET = (HAND_SET, "CustomHeight", "ConnectorOverrides")
# written first: switching "Bis zur Decke" remembers or brings back the own
# height (D289), the height written after it may differ
WRITE_FIRST = ("FollowsRoofSlope",)
# the worktop's entry in these JSON values is the same at every cabinet
# under one worktop
WORKTOP_ENTRIES = ("PartMaterials", "CabinetEdgeBands", "Scribes")


def _read_all(obj, source=None):
    out = {f.prop: _read(source(f.prop) if source else obj, f.prop) for f in fields.CABINET
           if _editable(f) or f.prop in EDITOR_SET}
    out[NAME] = str(getattr(obj, NAME, ""))
    return out


def _same(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return bool(a) == bool(b)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) < 1e-9
    return a == b


class CabinetModel:
    def __init__(self, obj, ctx=None):
        self.obj = obj
        self.ctx = ctx or Context(obj)
        if self.ctx.obj is None:
            self.ctx.obj = obj
        self.load()
        # CabinetThickness when the editor opened (thickness_question)
        self._first_general = self._saved["CabinetThickness"]

    def load(self):
        """(Re)read every value from the cabinet; forget all changes."""
        self._saved = _read_all(self.obj, self.ctx.source)
        self._values = dict(self._saved)

    def get(self, prop):
        return self._values[prop]

    def set(self, prop, value):
        """The user sets prop. Returns every property that changed with it
        (prop and the rules' cascade), for the editor to refresh."""
        if prop not in self._values:
            raise KeyError(prop)
        if prop == NAME:
            value = str(value).strip()
            if not value:                 # no empty name: keep the old one
                return set()
        if _same(self._values[prop], value):
            return set()
        self.ctx.before = dict(self._values)
        self._values[prop] = value
        self.ctx.user_edit = prop
        try:
            return {prop} | run_rules(self._values, {prop}, self.ctx)
        finally:
            self.ctx.user_edit = None
            self.ctx.before = None

    def apply_settings(self, new):
        """New project settings {prop: value} reach this cabinet (settings
        sync, D554): set them all, then run the rules as for any change.
        No user edit. Returns every property that changed."""
        changed = {p for p, v in new.items() if not _same(self._values[p], v)}
        if not changed:
            return set()
        self.ctx.before = dict(self._values)
        self._values.update({p: new[p] for p in changed})
        self.ctx.user_edit = None
        try:
            return changed | run_rules(self._values, changed, self.ctx)
        finally:
            self.ctx.before = None

    def entry(self, prop, path, default=None):
        return entry(self._values[prop], prop, path, default)

    def with_entry(self, prop, path, value):
        return with_entry(self._values[prop], prop, path, value)

    def changed(self):
        """{prop: value} that differ from the cabinet."""
        return {p: v for p, v in self._values.items() if not _same(v, self._saved[p])}

    def write(self):
        """Write the changed values to the cabinet (only those), then reread:
        the cabinet may react (e.g. HoeheEigen). The shared worktop values
        go to the whole worktop group (ctx.write_worktop). Returns what was
        written."""
        out = self.changed()
        own = [p for p in out if p not in WORKTOP_SHARED]
        for p in sorted(own, key=lambda p: p not in WRITE_FIRST):
            setattr(self.obj, p, out[p])
        if any(p in out for p in WORKTOP_SHARED + WORKTOP_ENTRIES):
            self.ctx.write_worktop(self.obj, {p: self._values[p] for p in WORKTOP_SHARED})
        self.load()
        return out

    def on_open(self):
        """Apply OPEN_RULES once (no user edit). Returns what they changed;
        it is a change like any other (OK writes it, Cancel drops it)."""
        out = set()
        for rule in OPEN_RULES:
            for p, v in rule(self._values, self.ctx).items():
                if not _same(self._values.get(p), v):
                    self._values[p] = v
                    out.add(p)
        return out

    # thickness helpers for the editor
    def parts_follow_again(self):
        """↺: every part thickness follows CabinetThickness again."""
        self._values[HAND_SET] = "[]"
        return {HAND_SET} | run_rules(self._values, {"CabinetThickness"}, self.ctx)

    def thickness_question(self):
        """Parts that keep their own thickness although CabinetThickness changed in
        this session (the editor asks on OK whether they follow too)."""
        general = float(self._values["CabinetThickness"])
        if _same(general, self._first_general):
            return []
        return [p for p in PART_THICKNESS
                if p in _hand_set(self._values) and not _same(self._values[p], general)]


# ── a new cabinet like another ────────────────────────────────────────────

# not taken over from a template cabinet: its place in a chain, the worktop's
# group setup and side panels, own dimensions, connector overrides (they
# belong to its joints) and view switches
NOT_COPIED = (NAME, "WorktopCornerJoint", "WorktopMaxLength", "EndPanelHeight",
              "EndPanelLamello", "EndPanelLeft", "EndPanelRight",
              "AttachMounting", "AttachSide", "AttachYOffset", "AttachZMode", "AttachZOffset",
              "CustomSizes", "CompartmentStops", "CompartmentWidths", "FrontsTransparent", "CustomHeight",
              "ShowFronts", "ShowFillers", "ConnectorOverrides")


# the look a cabinet of another kind takes from its neighbour (D72 a, user
# 2026-12-04): materials, decors, board thicknesses, grain. Sizes,
# construction and which edges get a band come from the kind's settings.
MATERIALS = ("CabinetMaterials", "PartMaterials", "CabinetGrain", "BackPanelGrain", "FrontGrain",
             "CabinetThickness", "TopThickness", "BottomThickness", "LeftSideThickness",
             "RightSideThickness", "PartThicknessCustom", "LippingThickness", "BackPanelThickness",
             "DoorThickness", "DoorLipping", "FillerThickness", "CoverPanelThickness")


def copy_materials(src, dst):
    """dst takes src's materials (MATERIALS), written like an edit."""
    dest = CabinetModel(dst)
    for p in MATERIALS:
        if p in dest._values and hasattr(src, p):
            dest._values[p] = _read(src, p)
    dest.write()


def copy_values(src, dst):
    """dst becomes like src ("Neuer Korpus" with a selected cabinet or empty
    space): every value the editor edits that src has, except NOT_COPIED.
    Written like an edit."""
    ctx = Context(src)
    dest = CabinetModel(dst)
    for p in dest._values:
        if p in NOT_COPIED:
            continue
        try:
            source = ctx.source(p)
        except Exception:
            source = src
        if hasattr(source, p):
            dest._values[p] = _read(source, p)
    dest.write()
