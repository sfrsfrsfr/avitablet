# AviTablet 5:3: builds the AviTab tablet in Blender (units: metres, 1 BU = 1 m).
#   blender -b --python make_tablet.py -- [out.blend] [--export]
#
# Body : 198 x 122 x 7 mm (screen + 3 mm flat glass + 1 mm chamfer all round),
#        outline corners R3, front rim 1 mm 45-degree chamfer, back rim R1.
#        (previous round-front version: avitablet_round_front.blend,
#        rebuild it with FRONT_CHAMFER = 0)
# Screen: 190 x 114 mm (5:3), flat, 0.2 mm in front of the glass face,
#         UV 0..1 -> use for the AviTab device texture (800x480 etc.).
# Output: avitablet.obj (body) + avitablet_screen.obj (screen),
#         same origin, each with its own colour + NRM texture.
# Orientation: screen faces -Y (Blender front view), long side along X,
#              origin at the centre of the body.
# Ball: centred on the top edge, sticking out 0.5 mm and 2 mm wide at the edge
#         (as the button, so the gaps to the front/back match): 2.5 mm ball,
#         only its cap is modelled, matte black. Clicking it hides the tablet
#         (ATTR_manip_toggle avitablet/state[0]); while hidden, an invisible
#         20 x 20 mm click spot at the tablet centre shows it again.
# Power button: 10 x 2 mm, 0.5 mm high, fully round ends and top rim, matte
#         silver, on the top edge, centre 45 mm from the left side;
#         ATTR_manip_toggle avitab/panel_powered.
# State: dataref avitablet/state[4] (as generic_tablet/state), created by the
#         xlua script xlua/avitablet/avitablet.lua:
#         [0] visibility (ANIM_hide 0 0),
#         [1] rotation x: tilt about the horizontal centre axis, -35..+35,
#             + = top edge away from the pilot (screen faces up),
#         [2] rotation y: reserved,
#         [3] rotation z: turn about the vertical centre axis, -35..+35,
#             + = screen faces right (as seen by the pilot).
#         Two invisible 10 x 10 mm handles on the left and right side at half
#         height (ATTR_manip_drag_xy): mouse left/right -> [3], up/down -> [1].
import bpy, bmesh, math, os, sys
from mathutils import Vector

MM = 0.001
SCR_W = 190.0                    # screen width; height from 5:3
SCR_H = SCR_W * 3.0 / 5.0
R_OUTLINE = 3.0                  # corner radius seen from the front
R_RIM = 1.0                      # back rim rounding (front too if no chamfer)
FRONT_CHAMFER = 1.0              # front rim chamfer, 0 = round with R_RIM
GLASS_MARGIN = 3.0               # screen edge -> start of chamfer, all round
BEZEL = GLASS_MARGIN + (FRONT_CHAMFER or R_RIM)      # screen edge -> body edge
W, H, D = SCR_W + 2 * BEZEL, SCR_H + 2 * BEZEL, 7.0   # body 198 x 122 x 7
SCR_GAP = 0.2                    # screen in front of the glass (the OBJ
                                 # exporter truncates to 0.1 mm, so > 0.1)
CORNER_SEGS = 16
RIM_SEGS = 4

# power button on the top edge (toggles avitab/panel_powered)
BTN_W, BTN_D, BTN_H = 10.0, 2.0, 0.5   # along the edge, across it, height
BTN_R = BTN_D / 2                # corner radius (top view): fully round ends
BTN_TOP_R = 0.3                  # rounding of the top rim
BTN_X_FROM_LEFT = 45.0           # button centre from the left side (screen view)
BTN_EMBED = 0.3                  # hidden part inside the body
BTN_SEGS = 8
BTN_DATAREF = "avitab/panel_powered"
BTN_TOOLTIP = "Avitab power"
# invisible click box of the button: a bit larger than the button and reaching
# down over the top of the front bezel (mm)
BTN_CLICK_END = 0.5              # beyond each end of the button
BTN_CLICK_ABOVE = 0.3            # above the button top
BTN_CLICK_DOWN = 2.5             # below the top edge, over the front
BTN_CLICK_FRONT = 0.2            # in front of the glass
BTN_CLICK_BACK = 0.2             # behind the button

# ball in the middle of the top edge; only the cap above the edge is modelled
BALL_H = BTN_H                   # sticks out above the top edge like the button
BALL_FOOT = BTN_D                # width where it meets the edge = button depth,
                                 # so the gaps to the front/back match the button's
BALL_D = ((BALL_FOOT / 2) ** 2 + BALL_H ** 2) / BALL_H   # ball diameter (2.5 mm)
BALL_EMBED = 0.3                 # hidden part of the cap inside the body
BALL_SEGS = (48, 24)             # sphere segments, rings
BALL_CLICK_W = 5.0               # ball click box: width along the edge;
                                 # front/back/height margins as the button's
BALL_TOOLTIP = "Hide Avitab"
SHOW_SPOT = 20.0                 # click spot at the centre while hidden (square)
SHOW_TOOLTIP = "Show Avitab"

# tilt (horizontal axis) and turn (vertical axis), dragged with two side handles
STATE_DATAREF = "avitablet/state"
VIS_DATAREF = STATE_DATAREF + "[0]"     # 1 = shown, 0 = hidden
TILT_DATAREF = STATE_DATAREF + "[1]"    # rotation x (Blender X)
TURN_DATAREF = STATE_DATAREF + "[3]"    # rotation z (Blender Z = vertical)
TILT_MAX = 35.0                  # degrees, both ways
TURN_MAX = 35.0                  # degrees, both ways
HANDLE_SIZE = 10.0               # click spot, seen from the front
HANDLE_GAP = 0.2                 # handle inner edge -> screen edge
HANDLE_DEPTH = (-4.0, 3.6)       # Blender y range (front ... back), mm
DRAG_PX = 500                    # mouse pixels for the full -35..+35 range
HANDLE_TOOLTIP = "Avitab tilt and turn"

# rotation in the screen plane, 0..90 degrees clockwise (seen by the pilot),
# dragged with the rotate spot off the screen's top right corner
SPIN_DATAREF = STATE_DATAREF + "[2]"    # rotation y (Blender Y = screen normal)
SPIN_MAX = 90.0                  # degrees, clockwise only (0 = landscape)
ROT_SPOT = 10.0                  # corner click spot, seen from the front (square)
ROT_GAP = HANDLE_GAP             # spot inner corner -> screen corner, both ways
ROT_TOOLTIP = "Rotate Avitab"

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
out = argv[0] if argv else "avitablet.blend"

# start empty
for coll in (bpy.data.objects, bpy.data.meshes, bpy.data.materials,
             bpy.data.cameras, bpy.data.lights):
    for idb in list(coll):
        coll.remove(idb)
sc = bpy.context.scene
sc.unit_settings.system = 'METRIC'
sc.unit_settings.length_unit = 'MILLIMETERS'
sc.unit_settings.scale_length = 1.0


def mat(name, rgb, rough, metal=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    m.diffuse_color = (*rgb, 1)
    return m


m_shell = mat("Tablet_Shell", (0.018, 0.014, 0.077), 0.45, 0.6)  # dark blue-purple anodised
m_glass = mat("Tablet_Glass", (0.005, 0.005, 0.005), 0.05)       # black bezel glass
m_screen = mat("Tablet_Screen", (0.02, 0.03, 0.05), 0.2)        # AviTab device
m_button = mat("Tablet_Button", (0.5, 0.5, 0.52), 0.6, 1.0)     # matte silver
m_ball = mat("Tablet_Ball", (0.004, 0.004, 0.004), 0.8)          # matte black

# ---- colour texture for X-Plane ------------------------------------------
# X-Plane OBJs carry no material colours: everything comes from TEXTURE.
# A small atlas of solid colour columns: u 0-0.5 shell, 0.5-0.75 glass,
# 0.75-0.875 button, 0.875-1 ball; faces are UV-mapped into the middle of
# their column.
TEX_NAME = "avitablet.png"
TEX_W, TEX_H = 64, 32
SHELL_SRGB = (36, 32, 78)       # dark blue with a touch of purple
GLASS_SRGB = (6, 6, 6)
BUTTON_SRGB = (190, 190, 195)   # silver
BALL_SRGB = (12, 12, 12)        # black
UV_SHELL, UV_GLASS = (0.25, 0.5), (0.625, 0.5)
UV_BUTTON, UV_BALL = (0.8125, 0.5), (0.9375, 0.5)


def column(x, shell, glass, button, ball):
    u = (x + 0.5) / TEX_W
    return (shell if u < 0.5 else glass if u < 0.75 else
            button if u < 0.875 else ball)


out_dir = os.path.dirname(os.path.abspath(out))
img = bpy.data.images.new(TEX_NAME, TEX_W, TEX_H, alpha=False)
px = []
for y in range(TEX_H):
    for x in range(TEX_W):
        c = column(x, SHELL_SRGB, GLASS_SRGB, BUTTON_SRGB, BALL_SRGB)
        px += [c[0] / 255, c[1] / 255, c[2] / 255, 1.0]
img.pixels = px
img.filepath_raw = os.path.join(out_dir, TEX_NAME)
img.file_format = 'PNG'
img.save()
img.filepath = "//" + TEX_NAME

# normal map, same layout (X-Plane with NORMAL_METALNESS):
#   R,G = normal x/y (128,128 = flat), B = metalness, A = gloss (255 = shiny)
NRM_NAME = "avitablet_NRM.png"
SHELL_NRM = (128, 128, 255, 150)    # metal, satin anodised
GLASS_NRM = (128, 128, 0, 245)      # non-metal, glossy glass
BUTTON_NRM = (128, 128, 255, 70)    # metal, matte
BALL_NRM = (128, 128, 0, 40)        # non-metal, matte
nrm = bpy.data.images.new(NRM_NAME, TEX_W, TEX_H, alpha=True)
nrm.colorspace_settings.name = 'Non-Color'
px = []
for y in range(TEX_H):
    for x in range(TEX_W):
        c = column(x, SHELL_NRM, GLASS_NRM, BUTTON_NRM, BALL_NRM)
        px += [v / 255 for v in c]
nrm.pixels = px
nrm.filepath_raw = os.path.join(out_dir, NRM_NAME)
nrm.file_format = 'PNG'
nrm.save()
nrm.filepath = "//" + NRM_NAME



def solid_png(name, rgba255, non_color):
    """4x4 single-colour PNG next to the .blend."""
    im = bpy.data.images.new(name, 4, 4, alpha=True)
    if non_color:
        im.colorspace_settings.name = 'Non-Color'
    im.pixels = [v / 255 for v in rgba255] * 16
    im.filepath_raw = os.path.join(out_dir, name)
    im.file_format = 'PNG'
    im.save()
    im.filepath = "//" + name
    return im


for m in (m_shell, m_glass, m_button, m_ball):  # show the texture in Blender too
    t = m.node_tree.nodes.new("ShaderNodeTexImage")
    t.image = img
    t.interpolation = 'Closest'
    m.node_tree.links.new(t.outputs["Color"],
                          m.node_tree.nodes["Principled BSDF"].inputs["Base Color"])

# screen = Avitab plugin device (ATTR_cockpit_device org.teamavitab.avitab ...),
# the id from AviTab.json
xs_ = m_screen.xplane
xs_.cockpit_feature = 'device'
xs_.device_name = 'Plugin Device'
xs_.plugin_device = 'org.teamavitab.avitab'
xs_.device_bus_1 = True
xs_.device_lighting_channel = 1
xs_.device_auto_adjust = True


def rounded_rect(w, h, r, segs):
    """CCW outline (x, z) of a rounded rectangle centred at the origin."""
    pts = []
    cx, cz = w / 2 - r, h / 2 - r
    for (sx, sz, a0) in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        for i in range(segs + 1):
            a = math.radians(a0 + 90 * i / segs)
            p = (sx * cx + r * math.cos(a), sz * cz + r * math.sin(a))
            if not pts or (abs(p[0] - pts[-1][0]) > 1e-9 or abs(p[1] - pts[-1][1]) > 1e-9):
                pts.append(p)
    if abs(pts[0][0] - pts[-1][0]) < 1e-9 and abs(pts[0][1] - pts[-1][1]) < 1e-9:
        pts.pop()
    return pts


# ---- body: outline in XZ, extruded along +Y (back) ----------------------
me = bpy.data.meshes.new("Tablet_Body")
bm = bmesh.new()
outline = rounded_rect(W * MM, H * MM, R_OUTLINE * MM, CORNER_SEGS)
front_y = -D / 2 * MM
verts = [bm.verts.new((x, front_y, z)) for x, z in outline]
front = bm.faces.new(verts)
front.normal_update()
if front.normal.y > 0:
    front.normal_flip()
ext = bmesh.ops.extrude_face_region(bm, geom=[front])
back_verts = [e for e in ext["geom"] if isinstance(e, bmesh.types.BMVert)]
bmesh.ops.translate(bm, verts=back_verts, vec=Vector((0, D * MM, 0)))
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

# rims = edges between a cap face and the side faces
def rim_edges(sign):
    return [e for e in bm.edges
            if any(f.normal.y * sign > 0.99 for f in e.link_faces)]

# front rim: 45 deg chamfer (or R_RIM rounding if FRONT_CHAMFER == 0)
if FRONT_CHAMFER > 0:
    bmesh.ops.bevel(bm, geom=rim_edges(-1), offset=FRONT_CHAMFER * MM,
                    offset_type='OFFSET', segments=1, affect='EDGES',
                    clamp_overlap=True)
else:
    bmesh.ops.bevel(bm, geom=rim_edges(-1), offset=R_RIM * MM,
                    offset_type='OFFSET', segments=RIM_SEGS, profile=0.5,
                    affect='EDGES', clamp_overlap=True)
# back rim: rounded
bmesh.ops.bevel(bm, geom=rim_edges(1), offset=R_RIM * MM, offset_type='OFFSET',
                segments=RIM_SEGS, profile=0.5, affect='EDGES',
                clamp_overlap=True)

# hard edges where faces meet at > 40 deg (keeps the chamfer crisp;
# Blender 4.1+ and the X-Plane exporter honour sharp edges directly)
for e in bm.edges:
    if len(e.link_faces) == 2 and e.calc_face_angle(0) > math.radians(40):
        e.smooth = False

bm.to_mesh(me)
bm.free()
body = bpy.data.objects.new("Tablet_Body", me)
sc.collection.objects.link(body)
me.materials.append(m_shell)
me.materials.append(m_glass)
for p in me.polygons:      # flat front cap = black glass
    if p.normal.y < -0.999 and p.center.y < front_y + 1e-6:
        p.material_index = 1
    p.use_smooth = abs(p.normal.y) < 0.999
buv = me.uv_layers.new(name="UVMap")
for p in me.polygons:
    for li in p.loop_indices:
        buv.data[li].uv = UV_GLASS if p.material_index == 1 else UV_SHELL
me.update()
try:
    bpy.ops.object.select_all(action='DESELECT')
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    bpy.ops.object.shade_auto_smooth(angle=math.radians(40))
except Exception:
    pass

# ---- power button: rounded block standing on the top edge ----------------
def rounded_block(name, w, d, h, r, segs, centre, embed, top_r=0.0):
    """Rounded rectangle (w along X, d along Y) extruded along +Z,
    top rim rounded with top_r."""
    m = bpy.data.meshes.new(name)
    b = bmesh.new()
    cx, cy, z0 = centre
    vs = [b.verts.new((cx + x, cy + y, z0 - embed))
          for x, y in rounded_rect(w, d, r, segs)]
    f = b.faces.new(vs)
    f.normal_update()
    if f.normal.z > 0:
        f.normal_flip()
    e = bmesh.ops.extrude_face_region(b, geom=[f])
    bmesh.ops.translate(b, vec=Vector((0, 0, embed + h)),
                        verts=[v for v in e["geom"] if isinstance(v, bmesh.types.BMVert)])
    bmesh.ops.recalc_face_normals(b, faces=b.faces)
    if top_r > 0:
        top = [ed for ed in b.edges
               if any(fc.normal.z > 0.999 for fc in ed.link_faces)]
        bmesh.ops.bevel(b, geom=top, offset=top_r, offset_type='OFFSET',
                        segments=3, profile=0.5, affect='EDGES',
                        clamp_overlap=True)
    for ed in b.edges:
        if len(ed.link_faces) == 2 and ed.calc_face_angle(0) > math.radians(40):
            ed.smooth = False
    for fc in b.faces:
        fc.smooth = abs(fc.normal.z) < 0.999
    b.to_mesh(m)
    b.free()
    m.materials.append(m_button)         # matte silver
    uvl = m.uv_layers.new(name="UVMap")
    for lp in uvl.data:
        lp.uv = UV_BUTTON
    m.update()
    o = bpy.data.objects.new(name, m)
    sc.collection.objects.link(o)
    return o


btn_centre = (-W / 2 * MM + BTN_X_FROM_LEFT * MM, 0.0, H / 2 * MM)
button = rounded_block("Tablet_Power", BTN_W * MM, BTN_D * MM, BTN_H * MM,
                       BTN_R * MM, BTN_SEGS, btn_centre, BTN_EMBED * MM,
                       BTN_TOP_R * MM)
# (the button's click area is the invisible box Tablet_Power_Click below)


# ---- ball: cap of a 10 mm sphere, centred on the top edge -------------------
def ball_cap(name):
    """The part of the ball above (top edge - BALL_EMBED); the rest would be
    inside the body or bulge out of the front/back faces, so it is cut off."""
    r = BALL_D / 2 * MM
    top = H / 2 * MM
    zc = top + BALL_H * MM - r                    # ball centre
    m = bpy.data.meshes.new(name)
    b = bmesh.new()
    bmesh.ops.create_uvsphere(b, u_segments=BALL_SEGS[0], v_segments=BALL_SEGS[1],
                              radius=r)
    bmesh.ops.translate(b, verts=b.verts, vec=Vector((0, 0, zc)))
    cut = top - BALL_EMBED * MM
    res = bmesh.ops.bisect_plane(b, geom=b.verts[:] + b.edges[:] + b.faces[:],
                                 plane_co=(0, 0, cut), plane_no=(0, 0, 1),
                                 clear_inner=True)
    rim = [e for e in res["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
    bmesh.ops.holes_fill(b, edges=rim, sides=0)
    bmesh.ops.recalc_face_normals(b, faces=b.faces)
    for f in b.faces:
        f.smooth = f.normal.z > -0.999            # flat only the hidden bottom
    b.to_mesh(m)
    b.free()
    m.materials.append(m_ball)                    # matte black
    uvl = m.uv_layers.new(name="UVMap")
    for lp in uvl.data:
        lp.uv = UV_BALL
    m.update()
    o = bpy.data.objects.new(name, m)
    sc.collection.objects.link(o)
    return o, zc


ball, ball_zc = ball_cap("Tablet_Ball")

# ---- screen: flat 5:3 quad, UV 0..1 ------------------------------------
sm = bpy.data.meshes.new("Tablet_AviTab")
sy = front_y - SCR_GAP * MM
hw, hh = SCR_W / 2 * MM, SCR_H / 2 * MM
sm.from_pydata([(-hw, sy, -hh), (hw, sy, -hh), (hw, sy, hh), (-hw, sy, hh)],
               [], [(0, 1, 2, 3)])
uv = sm.uv_layers.new(name="UVMap")
for li, (u, v) in zip(range(4), ((0, 0), (1, 0), (1, 1), (0, 1))):
    uv.data[li].uv = (u, v)
sm.materials.append(m_screen)
sm.update()
screen = bpy.data.objects.new("Tablet_AviTab", sm)
sc.collection.objects.link(screen)
ca = screen.xplane.customAttributes.add()       # clicks go to AviTab
ca.name, ca.value = "ATTR_manip_device", "hand org.teamavitab.avitab"   # no tooltip

# ---- handles: invisible click boxes on the left/right side ---------------
m_click = mat("Tablet_Click", (1.0, 0.3, 0.0), 0.5)
m_click.xplane.draw = False               # ATTR_draw_disable in the OBJ


def click_box(name, x0, x1, y0, y1, z0, z1):
    m = bpy.data.meshes.new(name)
    v = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    f = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    m.from_pydata(v, [], f)
    m.materials.append(m_click)
    uvl = m.uv_layers.new(name="UVMap")
    for lp in uvl.data:
        lp.uv = UV_GLASS
    m.update()
    o = bpy.data.objects.new(name, m)
    o.display_type = 'WIRE'
    sc.collection.objects.link(o)
    return o


def handle_box(name, x0, x1, y0, y1, z0, z1):
    o = click_box(name, x0, x1, y0, y1, z0, z1)
    mp = o.xplane.manip
    mp.enabled = True
    mp.type = 'drag_xy'                   # screen-space mouse drag
    mp.cursor = 'four_arrows'
    mp.dx, mp.dy = DRAG_PX, DRAG_PX
    mp.dataref1 = TURN_DATAREF            # mouse left/right
    mp.v1_min, mp.v1_max = -TURN_MAX, TURN_MAX
    mp.dataref2 = TILT_DATAREF            # mouse up/down (up = +)
    mp.v2_min, mp.v2_max = -TILT_MAX, TILT_MAX
    mp.tooltip = HANDLE_TOOLTIP
    return o


hx0 = (SCR_W / 2 + HANDLE_GAP) * MM
hx1 = hx0 + HANDLE_SIZE * MM
hz = HANDLE_SIZE / 2 * MM
hy0, hy1 = HANDLE_DEPTH[0] * MM, HANDLE_DEPTH[1] * MM
handle_l = handle_box("Tablet_Handle_L", -hx1, -hx0, hy0, hy1, -hz, hz)
handle_r = handle_box("Tablet_Handle_R", hx0, hx1, hy0, hy1, -hz, hz)
# rotate spot: invisible 10x10 mm square diagonally off the screen's top
# right corner (over the bezel corner and beyond the outline), so it does
# not cover the screen. It spins with the tablet: it carries its own copy of
# the spin animation, as XPlane2Blender takes the drag_rotate axis and range
# from the manipulator's own rotation (see spin_keys).
rx0 = (SCR_W / 2 + ROT_GAP) * MM
rz0 = (SCR_H / 2 + ROT_GAP) * MM
rs = ROT_SPOT * MM
rot_spot = click_box("Tablet_Rotate_Spot", rx0, rx0 + rs, hy0, hy1, rz0, rz0 + rs)
mp = rot_spot.xplane.manip
mp.enabled = True
mp.type = 'drag_rotate'                 # axis, centre and 0..90 from the animation
mp.autodetect_settings_opt_in = True
mp.cursor = 'rotate_medium'
mp.tooltip = ROT_TOOLTIP

# power button click box
bx = btn_centre[0]
bhw = (BTN_W / 2 + BTN_CLICK_END) * MM
top = H / 2 * MM
button_click = click_box("Tablet_Power_Click", bx - bhw, bx + bhw,
                         -(D / 2 + BTN_CLICK_FRONT) * MM, (BTN_D / 2 + BTN_CLICK_BACK) * MM,
                         top - BTN_CLICK_DOWN * MM, top + (BTN_H + BTN_CLICK_ABOVE) * MM)
mp = button_click.xplane.manip
mp.enabled = True
mp.type = 'toggle'
mp.cursor = 'hand'
mp.dataref1 = BTN_DATAREF
mp.v_on, mp.v_off = 1.0, 0.0
mp.tooltip = BTN_TOOLTIP


def toggle(o, dataref, tooltip):
    mp = o.xplane.manip
    mp.enabled = True
    mp.type = 'toggle'
    mp.cursor = 'hand'
    mp.dataref1 = dataref
    mp.v_on, mp.v_off = 1.0, 0.0
    mp.tooltip = tooltip


# ball click box: hides the tablet (it is hidden itself with the tablet)
bhw = BALL_CLICK_W / 2 * MM
ball_click = click_box("Tablet_Ball_Click", -bhw, bhw,
                       -(D / 2 + BTN_CLICK_FRONT) * MM, (BALL_FOOT / 2 + BTN_CLICK_BACK) * MM,
                       top - BTN_CLICK_DOWN * MM, top + (BALL_H + BTN_CLICK_ABOVE) * MM)
toggle(ball_click, VIS_DATAREF, BALL_TOOLTIP)

# show spot at the tablet centre: only there while the tablet is hidden.
# X-Plane geometry starts visible and ANIM_show only undoes an earlier hide,
# so the spot is hidden while the tablet is visible: ANIM_hide 1 1 state[0].
# It sits at the pivot, so it is not turned/tilted.
sh = SHOW_SPOT / 2 * MM
show_spot = click_box("Tablet_Show_Spot", -sh, sh, hy0, hy1, -sh, sh)
toggle(show_spot, VIS_DATAREF, SHOW_TOOLTIP)
d = show_spot.xplane.datarefs.add()
d.path = VIS_DATAREF
d.anim_type = 'hide'
d.show_hide_v1, d.show_hide_v2 = 1.0, 1.0


# ---- animation: per OBJ an outer "turn" empty and an inner "tilt" empty ----
def keyed_empty(name, dataref, vmax, axis, sign, hide=False):
    """Empty at the origin, rotated about Blender axis 'X' or 'Z' by
    sign * value degrees, keyed to dataref (-vmax..+vmax); optionally hidden
    while VIS_DATAREF == 0."""
    e = bpy.data.objects.new(name, None)
    sc.collection.objects.link(e)
    d = e.xplane.datarefs.add()
    d.path = dataref
    d.anim_type = 'transform'
    if hide:
        h = e.xplane.datarefs.add()
        h.path = VIS_DATAREF
        h.anim_type = 'hide'
        h.show_hide_v1, h.show_hide_v2 = 0.0, 0.0
    i = "XYZ".index(axis)
    for frame, v in ((1, -vmax), (2, 0.0), (3, vmax)):
        d.value = v
        e.keyframe_insert(data_path='xplane.datarefs[0].value', frame=frame)
        r = [0.0, 0.0, 0.0]
        r[i] = math.radians(sign * v)
        e.rotation_euler = r
        e.keyframe_insert(data_path='rotation_euler', frame=frame)
    for fc in e.animation_data.action.fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = 'LINEAR'
    return e


def spin_keys(o):
    """Rotation about Blender Y keyed to SPIN_DATAREF 0..SPIN_MAX:
    + = clockwise seen from the front (-Y) -> +rotation about Y.
    Frame 2 = 0 (rest), frame 3 = SPIN_MAX; frame 1 extrapolates to 0."""
    d = o.xplane.datarefs.add()
    d.path = SPIN_DATAREF
    d.anim_type = 'transform'
    for frame, v in ((2, 0.0), (3, SPIN_MAX)):
        d.value = v
        o.keyframe_insert(data_path='xplane.datarefs[0].value', frame=frame)
        o.rotation_euler = (0.0, math.radians(v), 0.0)
        o.keyframe_insert(data_path='rotation_euler', frame=frame)
    for fc in o.animation_data.action.fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = 'LINEAR'


def turn_and_tilt(prefix):
    # turn: + = screen (-Y) turns towards +X  -> +rotation about Z
    turn = keyed_empty(prefix + "_Turn", TURN_DATAREF, TURN_MAX, 'Z', +1, hide=True)
    # tilt: + = top edge (+Z) away from the pilot (+Y) -> -rotation about X
    tilt = keyed_empty(prefix + "_Tilt", TILT_DATAREF, TILT_MAX, 'X', -1)
    spin = bpy.data.objects.new(prefix + "_Spin", None)
    sc.collection.objects.link(spin)
    spin_keys(spin)
    sc.frame_set(2)                       # rest pose: all 0
    tilt.parent = turn
    spin.parent = tilt
    return turn, tilt, spin


sc.frame_set(2)
turn_body, tilt_body, spin_body = turn_and_tilt("Tablet")
turn_screen, tilt_screen, spin_screen = turn_and_tilt("Tablet_Screen")

# ---- mount: unanimated root empties for positioning the tablet ------------
# Move and rotate ONLY Tablet_Mount to place the tablet (e.g. against an
# imported cockpit OBJ). Never rotate the _Turn/_Tilt empties: their rotation
# is keyframed and is reset whenever the frame changes (also during export).
# Tablet_Screen_Mount copies Tablet_Mount's transform (Copy Transforms
# constraint), so the screen OBJ always gets the same placement.
mount_body = bpy.data.objects.new("Tablet_Mount", None)
mount_body.empty_display_type = 'ARROWS'
mount_body.empty_display_size = 0.05
sc.collection.objects.link(mount_body)
mount_screen = bpy.data.objects.new("Tablet_Screen_Mount", None)
mount_screen.empty_display_type = 'PLAIN_AXES'
mount_screen.empty_display_size = 0.03
sc.collection.objects.link(mount_screen)
ct = mount_screen.constraints.new('COPY_TRANSFORMS')
ct.target = mount_body
sc.frame_set(2)
turn_body.parent = mount_body
turn_screen.parent = mount_screen
sc.frame_set(2)
for o in (body, button, button_click, ball, ball_click, handle_l, handle_r):
    o.parent = spin_body                  # spins with the tablet
spin_keys(rot_spot)                       # spins itself (drag_rotate source)
sc.frame_set(2)
rot_spot.parent = tilt_body
show_spot.parent = mount_body
screen.parent = spin_screen

# ---- X-Plane export: two OBJs ---------------------------------------------
# The screen needs UV 0..1 for the device, so it would sample the whole
# body atlas, incl. the matte metal half of the NRM. It therefore goes into
# its own OBJ with uniform black / glossy-glass textures.
# Both OBJs share the origin: place them in the .acf with the same offsets.
OBJ_NAME = "avitablet"
SCR_OBJ_NAME = OBJ_NAME + "_screen"
SCR_TEX_NAME = SCR_OBJ_NAME + ".png"
SCR_NRM_NAME = SCR_OBJ_NAME + "_NRM.png"
solid_png(SCR_TEX_NAME, (*GLASS_SRGB, 255), False)
solid_png(SCR_NRM_NAME, GLASS_NRM, True)


def export_collection(name, objs, tex, nrm_tex):
    col = bpy.data.collections.new(name)
    sc.collection.children.link(col)
    for o in objs:
        sc.collection.objects.unlink(o)
        col.objects.link(o)
    col.xplane.is_exportable_collection = True
    lay = col.xplane.layer
    lay.name = name
    lay.export_type = 'cockpit'     # needed for ATTR_cockpit_device
    lay.texture = "//" + tex
    lay.texture_normal = "//" + nrm_tex
    lay.normal_metalness = True     # NORMAL_METALNESS + GLOBAL_specular 1


export_collection(OBJ_NAME, [mount_body, turn_body, tilt_body, spin_body, body, button,
                             button_click, ball, ball_click, handle_l, handle_r,
                             rot_spot, show_spot],
                  TEX_NAME, NRM_NAME)
export_collection(SCR_OBJ_NAME, [mount_screen, turn_screen, tilt_screen, spin_screen, screen],
                  SCR_TEX_NAME, SCR_NRM_NAME)

# ---- report ------------------------------------------------------------
bpy.context.view_layer.update()
def dims(o):
    return " x ".join(f"{d / MM:.2f}" for d in o.dimensions)
print("BODY   (mm):", dims(body), " faces:", len(me.polygons))
print("SCREEN (mm):", dims(screen), " ratio:", round(SCR_W / SCR_H, 4))
print("BUTTON CLICK (mm):", dims(button_click))
bz = [ (ball.matrix_world @ v.co).z for v in ball.data.vertices]
by = [ (ball.matrix_world @ v.co).y for v in ball.data.vertices]
print("BALL (mm): centre z", round(ball_zc / MM, 2), " top", round(max(bz) / MM, 2),
      " cut", round(min(bz) / MM, 2), " width", round(dims(ball).split(' x ')[0] and ball.dimensions.x / MM, 2),
      " depth y", round(min(by) / MM, 2), "..", round(max(by) / MM, 2))
print("HANDLES (mm):", dims(handle_l), " x from", round(hx0 / MM, 2), "to", round(hx1 / MM, 2))
print("BUTTON (mm):", dims(button), " centre x/z:",
      round(btn_centre[0] / MM, 2), round(btn_centre[2] / MM, 2))
flat = [p for p in me.polygons if p.material_index == 1][0]
xs = [me.vertices[v].co.x for v in flat.vertices]
zs = [me.vertices[v].co.z for v in flat.vertices]
print(f"FLAT GLASS (mm): {(max(xs)-min(xs))/MM:.2f} x {(max(zs)-min(zs))/MM:.2f}")

sc.frame_start, sc.frame_end = 1, 3     # the animation keys
sc.frame_set(2)                         # rest pose: tilt and turn 0
bpy.ops.wm.save_as_mainfile(filepath=bpy.path.abspath(out))
print("saved", out)

# ---- export the OBJ next to the .blend -----------------------------------
if "--export" in argv:
    bpy.ops.export.xplane_obj(filepath=out_dir + os.sep)
    for n in (OBJ_NAME, SCR_OBJ_NAME):
        print("exported", os.path.join(out_dir, n + ".obj"))
