# Renders the three preview views (front, top edge, back) of avitablet.blend.
#   blender -b avitablet.blend --python render_preview.py -- /tmp/prev
# writes /tmp/prev_0.png .. _2.png (1200 x 800); preview.png is the three
# side by side at 600 x 400 each. The invisible click areas are not rendered.
import bpy, sys
from mathutils import Vector
out = sys.argv[sys.argv.index("--")+1]
sc = bpy.context.scene
sc.frame_set(2)
sc.render.engine = 'CYCLES'; sc.cycles.samples = 64; sc.cycles.device = 'CPU'
sc.render.resolution_x, sc.render.resolution_y = 1200, 800
for o in bpy.data.objects:                       # invisible click areas
    if o.type == 'MESH' and o.active_material and o.active_material.name == 'Tablet_Click':
        o.hide_render = True
w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True
w.node_tree.nodes["Background"].inputs[0].default_value = (0.25, 0.27, 0.3, 1)
w.node_tree.nodes["Background"].inputs[1].default_value = 0.6
scr = bpy.data.materials["Tablet_Screen"].node_tree.nodes["Principled BSDF"]
scr.inputs["Base Color"].default_value = (0.05, 0.12, 0.25, 1)
scr.inputs["Roughness"].default_value = 0.8
for name, loc, e in (("k", (0.3, -0.4, 0.3), 40), ("f", (-0.4, -0.2, 0.1), 15)):
    l = bpy.data.lights.new(name, 'AREA'); l.energy = e; l.size = 0.3
    o = bpy.data.objects.new(name, l); o.location = loc; sc.collection.objects.link(o)
    o.rotation_euler = (Vector((0, 0, 0)) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
cam = bpy.data.cameras.new("c"); cam.clip_start = 0.001
c = bpy.data.objects.new("c", cam); sc.collection.objects.link(c); sc.camera = c
views = (((0.12, -0.3, 0.1), (0, 0, 0)),                 # front three-quarter
         ((0.0, -0.07, 0.105), (-0.027, 0, 0.0605)),      # top edge: button and ball
         ((-0.05, 0.3, 0.06), (0, 0, 0)))                 # back
for i, (loc, t) in enumerate(views):
    c.location = loc; c.rotation_euler = (Vector(t) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = f"{out}_{i}.png"; bpy.ops.render.render(write_still=True)

try:                                    # combine into preview.png if Pillow is there
    from PIL import Image
    ims = [Image.open(f"{out}_{i}.png").resize((600, 400)) for i in range(3)]
    sheet = Image.new("RGB", (1800, 400))
    for i, im in enumerate(ims):
        sheet.paste(im, (600 * i, 0))
    sheet.save(bpy.path.abspath("//preview.png"))
    print("saved preview.png")
except ImportError:
    print("Pillow not available in Blender's Python: combine the 3 images yourself")
