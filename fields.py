"""
fields.py - every property of a cabinet (CabinetFeature), in one table.

A cabinet gets ALL its properties when it is made (create()), with values
from the user's settings where a setting exists. Nothing else creates
cabinet properties: not the editor, not a builder.

Each Field says:
  prop       FreeCAD property name
  type       FreeCAD property type without the "App::Property" prefix
  group      group in FreeCAD's property view
  doc        tooltip in FreeCAD's property view
  setting    settings path: the value comes from the user's settings,
             and settings syncs it while the cabinet doesn't override it
  project    project path: the value comes from this file's settings
  default    constant start value (when there is no setting)
  choices    for Enumeration: a tuple, or "module.NAME" of a list elsewhere
  sync       follow later changes of the setting/project value while the
             cabinet doesn't override it (default: True when there is one)
  read_only  computed by the cabinet, shown greyed out
  hidden     not shown in the property view

Editor metadata (page, label, range, cascades) is added per field when the
editor pages move onto this table (editor rebuild Step 2).
"""
from dataclasses import dataclass
import importlib


@dataclass(frozen=True)
class Field:
    prop: str
    type: str
    group: str
    doc: str = ""
    setting: str = None
    project: str = None
    default: object = None
    choices: object = None
    sync: bool = None
    read_only: bool = False
    hidden: bool = False

    def _choices(self):
        if isinstance(self.choices, str):
            module, name = self.choices.rsplit(".", 1)
            return getattr(importlib.import_module(module), name)
        return self.choices or ()

    def choice_list(self):
        return list(self._choices())

    def choice_items(self):
        """[(label, value)] for a combo: German labels of a choices.py group."""
        c = self._choices()
        if isinstance(c, dict):
            import choices
            return choices.items(c)
        return [(v, v) for v in c]

    def start_value(self, doc):
        """Value for a new cabinet."""
        if self.setting:
            import settings
            return settings.get(self.setting)
        if self.project:
            import project
            return project.get(doc, self.project)
        return self.default


CABINET = (
    # 1 - dimensions
    Field('Width', 'Length', "1 - Dimensions",
          "Outer width in mm",
          default=600.0),
    Field('CornerJointTopLeft', 'Enumeration', "1 - Dimensions",
          'Corner joint top left: side runs through, or the top panel runs through',
          default='side_through', choices='choices.CORNER_TOP'),
    Field('CornerJointTopRight', 'Enumeration', "1 - Dimensions",
          'Corner joint top right: side runs through, or the top panel runs through',
          default='side_through', choices='choices.CORNER_TOP'),
    Field('CornerJointBottomLeft', 'Enumeration', "1 - Dimensions",
          'Corner joint bottom left: side runs through, or the bottom panel runs through',
          default='side_through', choices='choices.CORNER_BOTTOM'),
    Field('CornerJointBottomRight', 'Enumeration', "1 - Dimensions",
          'Corner joint bottom right: side runs through, or the bottom panel runs through',
          default='side_through', choices='choices.CORNER_BOTTOM'),
    Field('Height', 'Length', "1 - Dimensions",
          "Outer height in mm",
          default=720.0),
    # 1 - dimensions, kitchen (point 4, D562/D566-D568, user 2026-12-02): the
    # height comes from the worktop height / top line (model.rule_kitchen)
    Field('KitchenFollows', 'Bool', "1 - Dimensions",
          "Height from the kitchen: base cabinet from the worktop height, tall and wall cabinet from the top edge",
          setting='kitchen.follows', sync=False),
    Field('KitchenKind', 'Enumeration', "1 - Dimensions",
          "Standing cabinet in the kitchen: base cabinet (up to the worktop height) or tall cabinet (up to the "
          "top edge)",
          default='base', choices='choices.KITCHEN_KIND'),
    Field('WorktopHeight', 'Length', "1 - Dimensions",
          "Worktop height from the floor to the top of the worktop in mm",
          setting='kitchen.worktop_height'),
    Field('KitchenTopEdge', 'Length', "1 - Dimensions",
          "Top edge of the tall cabinets (and wall cabinets) from the floor in mm",
          setting='kitchen.top_edge'),
    Field('KitchenWallGap', 'Length', "1 - Dimensions",
          "Distance from the worktop to the bottom edge of the wall cabinet in mm",
          setting='kitchen.hang_distance'),
    Field('KitchenWallMode', 'Enumeration', "1 - Dimensions",
          "Wall cabinet: only the bottom edge follows, or the top edge too (then the height follows)",
          setting='kitchen.hang_mode', choices='choices.KITCHEN_WALL_MODE'),
    Field('TopThickness', 'Length', "1 - Dimensions",
          'Top panel thickness in mm',
          setting='material.cabinet_thickness'),
    Field('TopInset', 'Length', "1 - Dimensions",
          'Top panel inset from the top/bottom edge in mm'),
    Field('TopSetbackBack', 'Length', "1 - Dimensions",
          'Top panel setback at the back in mm'),
    Field('TopSetbackFront', 'Length', "1 - Dimensions",
          'Top panel setback at the front in mm'),
    Field('TopRailBackWidth', 'Length', "1 - Dimensions",
          'Top panel, back rail width in mm',
          setting='cabinet_kinds.base.rail_width'),
    Field('TopRailBackOrient', 'Enumeration', "1 - Dimensions",
          'Top panel, back rail lying flat or standing on edge',
          default='flat', choices='choices.RAIL_ORIENT'),
    Field('TopRailFrontWidth', 'Length', "1 - Dimensions",
          'Top panel, front rail width in mm',
          setting='cabinet_kinds.base.rail_width'),
    Field('TopRailFrontOrient', 'Enumeration', "1 - Dimensions",
          'Top panel, front rail lying flat or standing on edge',
          default='flat', choices='choices.RAIL_ORIENT'),
    Field('TopKind', 'Enumeration', "1 - Dimensions",
          'Top panel: full panel, rails, or none',
          default='board', choices='choices.PANEL_KIND'),
    Field('TopOverhangLeft', 'Length', "1 - Dimensions",
          'Top panel overhang left in mm'),
    Field('TopOverhangRight', 'Length', "1 - Dimensions",
          'Top panel overhang right in mm'),
    Field('TopOverhangFront', 'Length', "1 - Dimensions",
          'Top panel overhang front in mm'),
    Field('BackPanelConstruction', 'Enumeration', "1 - Dimensions",
          'Back panel construction',
          setting='back_panel.construction', choices='choices.BACK_PANEL'),
    Field('LeftSideScribeTop', 'Length', "1 - Dimensions",
          'Left side: cut allowance at the top in mm'),
    Field('LeftSideScribeBottom', 'Length', "1 - Dimensions",
          'Left side: cut allowance at the bottom in mm'),
    Field('LeftSideToFloor', 'Bool', "1 - Dimensions",
          'Left side runs down to the floor'),
    Field('LeftSideThickness', 'Length', "1 - Dimensions",
          'Left side thickness in mm',
          setting='material.cabinet_thickness'),
    Field('LeftSideSetbackBack', 'Distance', "1 - Dimensions",
          'Left side setback at the back in mm (negative = longer)'),
    Field('LeftSideSetbackFront', 'Distance', "1 - Dimensions",
          'Left side setback at the front in mm (negative = longer)'),
    Field('LeftSideKind', 'Enumeration', "1 - Dimensions",
          'Left side: panel or none',
          default='board', choices='choices.SIDE_KIND'),
    Field('RightSideScribeTop', 'Length', "1 - Dimensions",
          'Right side: cut allowance at the top in mm'),
    Field('RightSideScribeBottom', 'Length', "1 - Dimensions",
          'Right side: cut allowance at the bottom in mm'),
    Field('RightSideToFloor', 'Bool', "1 - Dimensions",
          'Right side runs down to the floor'),
    Field('RightSideThickness', 'Length', "1 - Dimensions",
          'Right side thickness in mm',
          setting='material.cabinet_thickness'),
    Field('RightSideSetbackBack', 'Distance', "1 - Dimensions",
          'Right side setback at the back in mm (negative = longer)'),
    Field('RightSideSetbackFront', 'Distance', "1 - Dimensions",
          'Right side setback at the front in mm (negative = longer)'),
    Field('RightSideKind', 'Enumeration', "1 - Dimensions",
          'Right side: panel or none',
          default='board', choices='choices.SIDE_KIND'),
    Field('Depth', 'Length', "1 - Dimensions",
          "Outer depth in mm (incl. back panel)",
          default=560.0),
    Field('BottomThickness', 'Length', "1 - Dimensions",
          'Bottom panel thickness in mm',
          setting='material.cabinet_thickness'),
    Field('BottomInset', 'Length', "1 - Dimensions",
          'Bottom panel inset from the top/bottom edge in mm'),
    Field('BottomSetbackBack', 'Length', "1 - Dimensions",
          'Bottom panel setback at the back in mm'),
    Field('BottomSetbackFront', 'Length', "1 - Dimensions",
          'Bottom panel setback at the front in mm'),
    Field('BottomRailBackWidth', 'Length', "1 - Dimensions",
          'Bottom panel, back rail width in mm',
          setting='cabinet_kinds.base.rail_width'),
    Field('BottomRailBackOrient', 'Enumeration', "1 - Dimensions",
          'Bottom panel, back rail lying flat or standing on edge',
          default='flat', choices='choices.RAIL_ORIENT'),
    Field('BottomRailFrontWidth', 'Length', "1 - Dimensions",
          'Bottom panel, front rail width in mm',
          setting='cabinet_kinds.base.rail_width'),
    Field('BottomRailFrontOrient', 'Enumeration', "1 - Dimensions",
          'Bottom panel, front rail lying flat or standing on edge',
          default='flat', choices='choices.RAIL_ORIENT'),
    Field('BottomKind', 'Enumeration', "1 - Dimensions",
          'Bottom panel: full panel, rails, or none',
          default='board', choices='choices.PANEL_KIND'),
    Field('BottomOverhangLeft', 'Length', "1 - Dimensions",
          'Bottom panel overhang left in mm'),
    Field('BottomOverhangRight', 'Length', "1 - Dimensions",
          'Bottom panel overhang right in mm'),
    Field('BottomOverhangFront', 'Length', "1 - Dimensions",
          'Bottom panel overhang front in mm'),

    # 2 - Material
    Field('LippingThickness', 'Length', '2 - Material',
          "Lipping thickness at the front (0 = no lipping)",
          setting='material.lipping_thickness'),
    Field('Scribes', 'String', '2 - Material',
          "Scribe per part and edge (JSON, scribe.py)"),
    Field('CutOuts', 'String', '2 - Material',
          "Cut-outs in cabinet boards (JSON list)"),
    Field('CabinetEdgeBands', 'String', '2 - Material',
          "Edge band per panel at the back/top/bottom (JSON, empty = project/default value)"),
    Field('CabinetGrain', 'Enumeration', '2 - Material',
          "Grain direction of the cabinet boards (only matters for veneer/patterned material), relative to the "
          "banded edge of each part: along = with the edge, across = 90° to it",
          project='cabinet.grain', choices='choices.GRAIN_EDGE'),
    Field('CabinetThickness', 'Length', '2 - Material',
          "Cabinet board thickness in mm",
          setting='material.cabinet_thickness'),
    Field('CabinetMaterials', 'String', '2 - Material',
          "Material per category in this cabinet (JSON, empty = default)"),
    Field('PartMaterials', 'String', '2 - Material',
          "Material per part (JSON, empty = cabinet/default)"),
    Field('BackPanelThickness', 'Length', '2 - Material',
          "Back panel thickness in mm",
          setting='material.back_panel_thickness'),
    Field('BackPanelGrain', 'Enumeration', '2 - Material',
          "Grain direction of the back panel (only matters for veneer/patterned material): vertical = with the "
          "height (default), horizontal = across",
          project='back_panel.grain', choices='choices.GRAIN_BACK'),

    # 2 - back panel
    Field('BackPanelInset', 'Length', "2 - Back panel",
          'Back panel inset from the back edge in mm'),
    Field('BackPanelRebateDepth', 'Length', "2 - Back panel",
          'Back panel rebate/groove depth in mm',
          default=12.0),
    Field('BackPanelRebateLeft', 'Bool', "2 - Back panel",
          'Back panel rebate/groove in the left side',
          setting='back_panel.rebate_left'),
    Field('BackPanelRebateTop', 'Bool', "2 - Back panel",
          'Back panel rebate/groove in the top panel',
          setting='back_panel.rebate_top'),
    Field('BackPanelRebateRight', 'Bool', "2 - Back panel",
          'Back panel rebate/groove in the right side',
          setting='back_panel.rebate_right'),
    Field('BackPanelCutBack', 'Length', "2 - Back panel",
          'Back panel cut smaller by this much per edge in mm',
          setting='back_panel.cut_back'),
    Field('BackPanelRebateBottom', 'Bool', "2 - Back panel",
          'Back panel rebate/groove in the bottom panel',
          setting='back_panel.rebate_bottom'),

    # 3 - interior
    Field('LooseShelfFrontGap', 'Length', "3 - Interior",
          "Gap at the front of the adjustable shelf in mm (from the cabinet, with an inset door from the back of "
          "the door leaf)",
          setting='interior.eb_offset_front'),
    Field('CompartmentStops', 'String', "3 - Interior",
          "Door stop centre side per compartment as CSV (one value per compartment): J = stop in the middle, N = "
          "no stop"),
    Field('CompartmentWidths', 'String', "3 - Interior",
          "Compartment widths as CSV, 0 = rest compartment"),
    Field('ShelfSetbackBack', 'Length', "3 - Interior",
          "Setback at the back for ALL shelves in mm",
          setting='interior.shelf_setback_back'),
    Field('ShelfSetbackFront', 'Length', "3 - Interior",
          "Setback at the front for ALL shelves in mm (e.g. room for an inset door)",
          setting='interior.shelf_setback_front'),
    Field('InteriorData', 'String', "3 - Interior",
          "Interior structure as JSON (partitions/divider boards)"),

    # 3b - fillers
    Field('FillerWidth', 'Length', "3b - Fillers",
          "Visible width in mm",
          setting='fillers.width'),
    Field('FillerThickness', 'Length', "3b - Fillers",
          "Depth/material thickness in mm",
          setting='fillers.strip_thickness'),
    Field('FillerKindLeft', 'Enumeration', "3b - Fillers",
          "Filler left: none, filler or front filler",
          default='none', choices='choices.FILLER_KIND'),
    Field('FillerKindTop', 'Enumeration', "3b - Fillers",
          "Filler top: none, filler or front filler",
          default='none', choices='choices.FILLER_KIND'),
    Field('FillerTopWholeRow', 'Bool', "3b - Fillers",
          "Filler top in one piece over the whole row (row_pieces.py)"),
    Field('FillerKindRight', 'Enumeration', "3b - Fillers",
          "Filler right: none, filler or front filler",
          default='none', choices='choices.FILLER_KIND'),
    Field('FillerOverlap', 'Length', "3b - Fillers",
          "Overlap on the cabinet in mm (front filler only)",
          setting='fillers.overlap'),
    Field('ShowFillers', 'Bool', "3b - Fillers",
          "Show fillers in the shape and the build list",
          default=True),

    # 3c - cover panels
    Field('CoverPanelScribeBack', 'Length', "3c - Outer sides",
          "Overhang at the back (to fit on site, 0 = exact)"),
    Field('CoverPanelScribeTop', 'Length', "3c - Outer sides",
          "Overhang at the top (to fit to the ceiling, 0 = exact)"),
    Field('CoverPanelScribeBottom', 'Length', "3c - Outer sides",
          "Overhang at the bottom (to fit to the floor, 0 = exact)"),
    Field('CoverPanelLeft', 'Bool', "3c - Outer sides",
          "Decor panel outside on the left"),
    Field('CoverPanelRight', 'Bool', "3c - Outer sides",
          "Decor panel outside on the right"),
    Field('CoverPanelThickness', 'Length', "3c - Outer sides",
          "Thickness of the outer side in mm",
          setting='cover_panels.strip_thickness'),

    # 3c - chain
    Field('AttachedTo', 'XLink', "3c - Run",
          "Cabinet this one is attached to (empty = place freely)"),
    Field('AttachMounting', 'Enumeration', "3c - Run",
          "floor = stands on the floor, wall = hangs (e.g. wall cabinet)",
          default='floor', choices='choices.MOUNTING'),
    Field('AttachSide', 'Enumeration', "3c - Run",
          "Which side of AttachedTo: 'same' = directly above (wall cabinet on a standing one) or directly below "
          "(standing one on a wall cabinet), without side/corner",
          default='left', choices='choices.ATTACH_SIDE'),
    Field('AttachYOffset', 'Distance', "3c - Run",
          "Only with AttachMounting = wall AND AttachedTo = floor cabinet: extra Y offset in mm (+/-) from the "
          "back flush position"),
    Field('AttachZMode', 'Enumeration', "3c - Run",
          "Only with AttachMounting = wall AND AttachedTo = floor cabinet: relative = Z from the top edge of "
          "AttachedTo, absolute = Z from the floor (0)",
          default='relative', choices='choices.ATTACH_Z_MODE'),
    Field('AttachZOffset', 'Distance', "3c - Run",
          "Only with AttachMounting = wall AND AttachedTo = floor cabinet: Z offset in mm (+/-), relative to the "
          "neighbour top edge or absolute from the floor, see AttachZMode"),
    Field('FillerCornerAllowanceLeft', 'Length', "3c - Run",
          "Automatic: extra width of the left filler to close the corner gap (0 = no corner)",
          read_only=True),
    Field('FillerCornerAllowanceRight', 'Length', "3c - Run",
          "Automatic: extra width of the right filler to close the corner gap (0 = no corner)",
          read_only=True),
    Field('PlinthCornerAllowanceLeft', 'Length', "3c - Run",
          "Automatic: the plinth front goes this much further on the left, up to the plinth around the "
          "corner (0 = no corner)",
          read_only=True),
    Field('PlinthCornerAllowanceRight', 'Length', "3c - Run",
          "Automatic: the plinth front goes this much further on the right, up to the plinth around the "
          "corner (0 = no corner)",
          read_only=True),

    # 3d - roof slope
    Field('RoofSlopeLid', 'Enumeration', "3d - Roof slope",
          "Slope left/right: top sloped, or straight with a front filler",
          default='sloped', choices='choices.ROOF_SLOPE_LID'),
    Field('FollowsRoofSlope', 'Bool', "3d - Roof slope",
          "The cabinet goes up to the ceiling of the room"),
    Field('CustomHeight', 'Length', "3d - Roof slope",
          "Own height before the cabinet went up to the ceiling",
          hidden=True),

    # 3d - room
    Field('RoomDistance', 'Length', "3d - Room",
          "Distance of the left side from the corner at the wall start"),
    Field('RoomTurned', 'Bool', "3d - Room",
          "Front to the wall (kitchen island, back to back)"),
    Field('RoomFromRight', 'Bool', "3d - Room",
          "Distance from the right corner to the right side"),
    Field('RoomFromWall', 'Length', "3d - Room",
          "Distance from the wall (kitchen island), 0 = at the wall"),
    Field('RoomWall', 'Integer', "3d - Room",
          "Stands at this wall of the room (0 = free)"),

    # 4 - plinth
    Field('FootDiameter', 'Length', "4 - Plinth",
          "Diameter of the feet in mm",
          setting='plinth.foot_diameter'),
    Field('FootHeight', 'Length', "4 - Plinth",
          "Height of the plastic feet in mm",
          setting='plinth.foot_height'),
    Field('PlinthHeight', 'Length', "4 - Plinth",
          "Height of the plinth panel in mm",
          setting='plinth.height'),
    Field('PlinthSetback', 'Distance', "4 - Plinth",
          "Offset of the plinth panel from the cabinet front edge in mm (negative: further forward)",
          setting='plinth.setback'),
    Field('PlinthFlushFronts', 'Bool', "4 - Plinth",
          "Plinth panel flush with the face of the fronts (D112 c)", default=False),
    Field('PlinthSetbackBack', 'Length', "4 - Plinth",
          "Offset of the plinth panel at the back from the cabinet edge in mm"),
    Field('PlinthSetbackLeft', 'Length', "4 - Plinth",
          "Offset of the plinth panel on the left from the cabinet edge in mm"),
    Field('PlinthSetbackRight', 'Length', "4 - Plinth",
          "Offset of the plinth panel on the right from the cabinet edge in mm"),
    Field('PlinthBack', 'Bool', "4 - Plinth",
          "Plinth panel at the back too"),
    Field('PlinthLeft', 'Bool', "4 - Plinth",
          "Plinth panel on the left too"),
    Field('PlinthRight', 'Bool', "4 - Plinth",
          "Plinth panel on the right too"),
    Field('PlinthKind', 'Enumeration', "4 - Plinth",
          "Kind of plinth",
          setting='plinth.type', choices='choices.PLINTH_KIND'),
    Field('PlinthWholeRow', 'Bool', "4 - Plinth",
          "Plinth panel in one piece over the whole row (row_pieces.py)"),

    # 4b - worktop
    Field('Worktop', 'Bool', "4b - Worktop",
          "Worktop on top of the cabinet"),
    Field('WorktopMake', 'Enumeration', "4b - Worktop",
          "How the worktop is made: board with edge band, catalog worktop, glued panel, glued up",
          setting='worktop.make', choices='choices.WORKTOP_MAKE'),
    Field('WorktopThickness', 'Length', "4b - Worktop",
          "Thickness of the worktop in mm",
          setting='worktop.thickness', sync=False),
    Field('WorktopCorner', 'LinkHidden', "4b - Worktop",
          "Worktop over a corner: the cabinet that carries the worktop of the other row"),
    Field('WorktopCornerJoint', 'String', "4b - Worktop",
          "Joint over the corner: through, butt or mitre (empty = the longer row runs through)"),
    Field('WorktopOverhangBack', 'Length', "4b - Worktop",
          "Overhang at the back from the cabinet in mm"),
    Field('WorktopOverhangLeft', 'Length', "4b - Worktop",
          "Overhang on the left from the cabinet in mm"),
    Field('WorktopMaxLength', 'Length', "4b - Worktop",
          "Longest board in mm, longer ones are split (0 = length of the raw board)"),
    Field('WorktopWith', 'LinkListHidden', "4b - Worktop",
          "More cabinets under this worktop"),
    Field('WorktopRadius', 'Length', "4b - Worktop",
          "Radius of the rounding in mm",
          setting='worktop.radius', sync=False),
    Field('WorktopOverhangRight', 'Length', "4b - Worktop",
          "Overhang on the right from the cabinet in mm"),
    Field('WorktopRoundCorners', 'Bool', "4b - Worktop",
          "Free front corners rounded (seen from above)"),
    Field('WorktopRoundFront', 'Bool', "4b - Worktop",
          "Front edge rounded at the top"),
    Field('WorktopOverhangFront', 'Length', "4b - Worktop",
          "Overhang at the front from the cabinet in mm"),
    Field('EndPanelHeight', 'Length', "4b - Worktop",
          "Height of the end panel from the top of the worktop in mm (0 = down to the floor)"),
    Field('EndPanelLamello', 'Bool', "4b - Worktop",
          "End panel with Lamello (otherwise glue only)",
          default=True),
    Field('EndPanelLeft', 'String', "4b - Worktop",
          "End panel left: empty, mitre, butt_board (worktop on top) or butt_end_panel"),
    Field('EndPanelRight', 'String', "4b - Worktop",
          "End panel right: empty, mitre, butt_board (worktop on top) or butt_end_panel"),

    # 5 - doors
    Field('FrontGrain', 'Enumeration', "5 - Doors",
          "Grain direction of the fronts (for the cutting plan): vertical = grain runs with the height, "
          "horizontal = across",
          setting='doors.grain_direction', choices='choices.GRAIN_FRONT'),
    Field('FrontsTransparent', 'Bool', "5 - Doors",
          "Show doors/fronts (incl. interior) see-through, to see the parts behind them",
          setting='display.fronts_transparent', sync=False),
    Field('MountingPlate', 'Enumeration', "5 - Doors",
          "Mounting plate of the cup hinges: cross plate or linear",
          setting='doors.mounting_plate', choices='choices.MOUNTING_PLATE'),
    Field('DoorLipping', 'Length', "5 - Doors",
          "Lipping thickness of the door in mm",
          setting='doors.lipping'),
    Field('DoorThickness', 'Length', "5 - Doors",
          "Door thickness in mm",
          setting='doors.thickness'),
    Field('DoorHalfOverlay', 'Length', "5 - Doors",
          "Overlay on the divider when both sides have doors",
          setting='doors.half_overlay'),
    Field('DoorPosition', 'Enumeration', "5 - Doors",
          "overlay = in front of the cabinet / inset = between the boards",
          setting='doors.position', choices='choices.DOOR_POSITION'),
    Field('DoorSetback', 'Length', "5 - Doors",
          "Projection of the door in front of the cabinet in mm",
          setting='doors.setback'),
    Field('DoorSetbackInset', 'Length', "5 - Doors",
          "Setback of the inset door behind the lipping front edge (Y=0) in mm, independent of DoorGap (which "
          "only sets the gap all round)",
          setting='doors.setback_inset'),
    Field('DoorGap', 'Length', "5 - Doors",
          "Gap all round in mm",
          setting='doors.gap'),
    Field('DoorFullOverlay', 'Length', "5 - Doors",
          "Overlay on the divider when the neighbouring section is open",
          setting='doors.full_overlay'),
    Field('ShowFronts', 'Bool', "5 - Doors",
          "Show doors/fronts (incl. interior) in the shape and the build list",
          default=True),

    # 5 - drawing
    Field('CustomSizes', 'String', "5 - Drawing",
          "Own dimensions on the part sheets (JSON, custom_sizes.py)"),

    # 5c - drawers
    Field('SpacerThickness', 'Length', "5c - Drawers",
          "Spacer (hinge clearance with door + inner runner): thickness in mm",
          setting='spacer.thickness'),
    Field('SpacerHeight', 'Length', "5c - Drawers",
          "Spacer: height in mm",
          setting='spacer.height'),
    Field('SpacerDepth', 'Length', "5c - Drawers",
          "Spacer: depth in mm (0 = full drawer depth)",
          setting='spacer.depth'),
    Field('SpacerZOffset', 'Distance', "5c - Drawers",
          "Spacer: Z start relative to the bottom edge of the box in mm (negative = below)",
          setting='spacer.z_offset'),
    Field('DrawerSystem', 'Enumeration', "5c - Drawers",
          "Dovetailed on Actro or a Hettich system with metal side walls",
          setting='drawer_boxes.system', choices='choices.DRAWER_SYSTEM'),
    Field('DrawerGapBottom', 'Length', "5c - Drawers",
          "Inner drawer: distance of the lowest drawer from the compartment bottom in mm (the compartment bottom "
          "is already above the bottom panel, this is only the extra gap)",
          setting='drawer_boxes.distance_bottom'),
    Field('DrawerBoxGapBottom', 'Length', "5c - Drawers",
          "Built-in drawer/door stack: mounting gap for the runner of the drawer box (not the front) from the "
          "compartment bottom or from the bottom edge of the stack slot",
          setting='drawer_boxes.distance_bottom_box'),
    Field('DrawerBottomHeightBuiltIn', 'Length', "5c - Drawers",
          "Groove bottom from the lower edge of the side in mm (built-in)",
          setting='drawer_boxes.bottom_height_built_in'),
    Field('DrawerBottomHeightInner', 'Length', "5c - Drawers",
          "Groove bottom from the lower edge of the side in mm (inner)",
          setting='drawer_boxes.bottom_height_inner'),
    Field('DrawerBottomThickness', 'Length', "5c - Drawers",
          "Drawer bottom thickness in mm",
          setting='drawer_boxes.bottom_thickness'),
    Field('DrawerFirstFinger', 'Length', "5c - Drawers",
          "Height of the first finger in mm",
          setting='drawer_boxes.first_finger'),
    Field('DrawerGap', 'Length', "5c - Drawers",
          "Gap between stacked drawers and to the compartment top in mm",
          setting='drawer_boxes.joint_gap'),
    Field('DrawerBoxDeduction', 'Length', "5c - Drawers",
          'Drawer box height = front height minus this, in mm',
          setting='drawer_boxes.box_deduction_front'),
    Field('DrawerClearanceBehindDoor', 'Length', "5c - Drawers",
          'Gap between a door and the drawer behind it in mm',
          setting='drawer_boxes.clearance_behind_door'),
    Field('DrawerGrooveDepth', 'Length', "5c - Drawers",
          "Groove depth into the wood in mm",
          setting='drawer_boxes.groove_depth'),
    Field('DrawerSideThickness', 'Length', "5c - Drawers",
          "Wall thickness of the drawer box in mm",
          setting='drawer_boxes.wall_thickness'),
    Field('DrawerFingerPitch', 'Length', "5c - Drawers",
          "Finger pitch in mm",
          setting='drawer_boxes.finger_pitch'),

    # 6 - Info
    Field('Collisions', 'String', '6 - Info',
          "Parts that touch a door (JSON list, automatic)",
          default='[]', read_only=True),
    Field('PartThicknessCustom', 'String', '6 - Info',
          "Parts whose thickness was set by hand (JSON list); they don't follow the cabinet thickness",
          default='[]', read_only=True),
    Field('BuildList', 'String', '6 - Info',
          "Build list as JSON (automatic)",
          read_only=True),
    Field('Overridden', 'String', '6 - Info',
          "Fields that differ from the project default (JSON list, managed automatically)",
          default='[]', read_only=True),
    Field('ConnectorOverrides', 'String', '6 - Info',
          "Connector values that differ per joint from the category default (JSON dict {joint_id: {field: value}})",
          default='{}', read_only=True),

)

BY_PROP = {f.prop: f for f in CABINET}

# property -> settings path, for override tracking and the settings sync
SETTING_OF = {f.prop: f.setting or f.project for f in CABINET
              if (f.setting or f.project) and f.sync is not False}


def ensure(obj):
    """On opening a drawing: add a property the field table has but the
    cabinet not yet (with its start value), and give a length that may now be
    negative its new type, keeping the value (user 2026-12-07: plinth setback
    forward). Returns True when something changed."""
    changed = False
    missing = [f for f in CABINET if not hasattr(obj, f.prop)]
    if missing:
        create(obj, missing)
        changed = True
    for f in CABINET:
        want = "App::Property" + f.type
        if f.type == "Distance" and obj.getTypeIdOfProperty(f.prop) == "App::PropertyLength":
            value = float(getattr(obj, f.prop))
            obj.removeProperty(f.prop)
            obj.addProperty(want, f.prop, f.group, f.doc)
            setattr(obj, f.prop, value)
            changed = True
    return changed


def create(obj, only=None):
    """Add every cabinet property (or those in only) to obj, with its start value."""
    doc = obj.Document
    for f in (CABINET if only is None else only):
        obj.addProperty("App::Property" + f.type, f.prop, f.group, f.doc)
        if f.type == "Enumeration":
            choices = f.choice_list()
            setattr(obj, f.prop, choices)
            value = f.start_value(doc)
            # a setting that is no longer a choice falls back to the first one
            setattr(obj, f.prop, value if value in choices else choices[0])
        elif not f.type.startswith(("Link", "XLink")):
            value = f.start_value(doc)
            if value is not None:
                setattr(obj, f.prop, value)
        if f.hidden:
            obj.setEditorMode(f.prop, 2)
        elif f.read_only:
            obj.setEditorMode(f.prop, 1)
