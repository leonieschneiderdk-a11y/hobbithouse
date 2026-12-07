"""Hobbit-house living room, rebuilt as a real 3D room from the 'Living Room & Fireplace' image and the owner's floor
sketch. A rounded, many-sided room that narrows toward the back, under a dark timber vault that curves down at both ends,
close-set heavy ribs strung with fairy lights, black iron candle chandeliers, a big fieldstone fireplace with an arched
firebox, a long raised hearth and a heavy mantel dressed with candles and ivy. A huge curved sofa heaped with throws and
patterned cushions wraps around an octagonal coffee table on a dark Persian rug; leather armchairs and a pouf complete the
ring, and three arched windows with window seats curve around the back. Seats more than twelve people.

Blender axes: the back (window) wall is at y = 0, the room runs toward the camera to y = -L, x is left/right.

    python blender/rooms/living.py --render docs/rooms/living.png --samples 96 --glb assets/rooms/living/living.glb
"""
import argparse, json, math, os, sys, random
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy, bmesh
from mathutils import Vector, Matrix
from hero_room import A, pbr, flat, image_mat, obj_from_bm, box_uv, box, cyl, torus, cut, model, light, candle
from kitchen import leaf_cluster, group, kid, tex_mat, mat_alpha, arch_cutter_y, stone_arch, bouquet
from hallway import pillow, blocks
from spa import candles_cluster
from cellar import candle_chandelier
from bedroom import lamp, throw
import office

L = 14.5
RW = 5.0                                                   # half width of the room's middle section
WALL_H, APEX = 2.75, 4.6
PLAN = [(-2.4, 0.0), (2.4, 0.0), (RW, -4.0), (RW, -11.0), (2.8, -L), (-2.8, -L), (-RW, -11.0), (-RW, -4.0)]   # walls, clockwise from the back
FY = -7.4                                                  # fireplace centre along the right wall
T = (-0.6, -8.6)                                           # the coffee table, the curved sofa wraps around it
rnd = random.Random(173)
CAMS = {'main': (2.3, -13.5, 1.62, 84, 13, 15), 'fire': (-0.4, -12.6, 1.6, 84, -40, 17), 'back': (2.4, -9.0, 1.65, 85, 10, 16)}

def K(*p): return A('assets', 'rooms', 'living', *p)

def dist_in(x, y):
    """Signed distance from (x, y) to the plan outline, positive inside."""
    best = 1e9; inside = True; n = len(PLAN)
    for i in range(n):
        (ax, ay), (bx, by) = PLAN[i], PLAN[(i + 1) % n]
        ex, ey = bx - ax, by - ay; ll = ex * ex + ey * ey
        t = max(0.0, min(1.0, ((x - ax) * ex + (y - ay) * ey) / ll)); px, py = ax + t * ex, ay + t * ey
        best = min(best, math.hypot(x - px, y - py))
        if ex * (y - ay) - ey * (x - ax) > 0: inside = False          # the plan runs clockwise: inside is to the right of every edge
    return best if inside else -best

def ceil_z(x, y):
    s = max(0.0, min(1.0, dist_in(x, y) / RW))
    return WALL_H + (APEX - WALL_H) * math.sqrt(max(0.0, 1 - (1 - s) ** 2))

def sweep3d(name, pts, w, d, mat, up=(0, 0, 1)):
    """A rectangular timber section swept along a 3D polyline."""
    cu = bpy.data.curves.new(name, 'CURVE'); cu.dimensions = '3D'; sp = cu.splines.new('POLY'); sp.points.add(len(pts) - 1)
    for i, p in enumerate(pts): sp.points[i].co = (*p, 1)
    prof = bpy.data.curves.new(name + '_p', 'CURVE'); ps = prof.splines.new('POLY'); ps.points.add(3)
    for i, (a, b) in enumerate(((-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, d / 2), (-w / 2, d / 2))): ps.points[i].co = (a, b, 0, 1)
    ps.use_cyclic_u = True; po = bpy.data.objects.new(name + '_p', prof); bpy.context.scene.collection.objects.link(po)
    cu.bevel_mode = 'OBJECT'; cu.bevel_object = po; cu.use_fill_caps = True; cu.twist_mode = 'MINIMUM'
    o = bpy.data.objects.new(name, cu); bpy.context.scene.collection.objects.link(o); o.data.materials.append(mat)
    bpy.ops.object.select_all(action='DESELECT'); bpy.context.view_layer.objects.active = o; o.select_set(True); bpy.ops.object.convert(target='MESH'); o.select_set(False)
    bpy.data.objects.remove(po, do_unlink=True); box_uv(o, 1.2); return o

def sector(name, cx, cy, r0, r1, a0, a1, z0, z1, mat, seg=48, bevel=0.04):
    """A solid annular sector (a slice of a ring), for the curved sofa."""
    bm = bmesh.new(); rows = []
    for i in range(seg + 1):
        a = a0 + (a1 - a0) * i / seg; c, s = math.cos(a), math.sin(a)
        rows.append([bm.verts.new((cx + c * r, cy + s * r, z)) for (r, z) in ((r0, z0), (r1, z0), (r1, z1), (r0, z1))])
    for i in range(seg):
        for j in range(4): bm.faces.new((rows[i][j], rows[i + 1][j], rows[i + 1][(j + 1) % 4], rows[i][(j + 1) % 4]))
    bm.faces.new(list(reversed(rows[0]))); bm.faces.new(rows[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    o = obj_from_bm(name, bm, mat, True); box_uv(o, 1.0)
    if bevel: b = o.modifiers.new('bevel', 'BEVEL'); b.width = bevel; b.segments = 3; b.limit_method = 'ANGLE'
    return o

def drape(w, y0, y1, z, mat, drop, loc, rz):
    """A blanket (bedroom.throw) built at the origin and turned into place; textured ones get UVs from their final position."""
    o = throw(-w / 2, w / 2, y0, y1, z, mat, drop); o.location = loc; o.rotation_euler = (0, 0, rz)
    bpy.context.view_layer.update(); box_uv(o, 0.9); return o

def curved_sofa(cx, cy, r_in, r_out, a0, a1, mat, cush, throws, legs):
    """A deep sofa curving around (cx, cy) from angle a0 to a1 (radians, anticlockwise), seats facing the centre."""
    back = 0.3; arm = 0.28
    sector('sofa base', cx, cy, r_in, r_out, a0, a1, 0.1, 0.42, mat)
    sector('sofa back', cx, cy, r_out - back, r_out, a0, a1, 0.42, 1.0, mat, bevel=0.07)
    rm = (r_in + r_out) / 2; da = arm / rm
    for (b0, b1) in ((a0, a0 + da), (a1 - da, a1)):
        sector('sofa arm', cx, cy, r_in, r_out - back + 0.02, b0, b1, 0.42, 0.72, mat, 8, 0.08)
        am = (b0 + b1) / 2; pillow(cx + math.cos(am) * (r_in + r_out - back) / 2, cy + math.sin(am) * (r_in + r_out - back) / 2, 0.73, arm + 0.04, r_out - back - r_in, 0.1, mat, 0, am + math.pi / 2)
    for k in range(14):
        a = a0 + (a1 - a0) * (k + 0.5) / 14
        for r in (r_in + 0.1, r_out - 0.1): cyl('sofa foot', 0.035, 0.1, (cx + math.cos(a) * r, cy + math.sin(a) * r, 0.05), (0, 0, 0), legs, 10)
    s0, s1 = a0 + da, a1 - da; rs = (r_in + r_out - back) / 2; n = max(1, round((s1 - s0) * rs / 0.82)); dd = (s1 - s0) / n
    for i in range(n):
        a = s0 + (i + 0.5) * dd; c, s = math.cos(a), math.sin(a); rz = a + math.pi / 2
        pillow(cx + c * rs, cy + s * rs, 0.5, dd * rs - 0.03, r_out - back - r_in - 0.05, 0.17, mat, 0, rz)
        rb = r_out - back - 0.16; pillow(cx + c * rb, cy + s * rb, 0.8, dd * rb - 0.05, 0.24, 0.5, mat, 0.2, rz)
        for k in range(rnd.choice((1, 2, 2))):
            rc = rb - 0.2 - 0.08 * k; ao = a + rnd.uniform(-0.3, 0.3) * dd
            pillow(cx + math.cos(ao) * rc, cy + math.sin(ao) * rc, 0.84 - 0.05 * k, 0.46, 0.14, 0.44, rnd.choice(cush), 0.3, ao + math.pi / 2 + rnd.uniform(-0.3, 0.3))
    for k, m in enumerate(throws):                                       # throws over the back, others spilling across the seats
        a = s0 + (s1 - s0) * (k + 0.5) / len(throws) + rnd.uniform(-0.1, 0.1); c, s = math.cos(a), math.sin(a)
        if k % 2 == 0: drape(rnd.uniform(0.8, 1.1), -0.38, 0.05, 1.02, m, 0.5, (cx + c * (r_out - 0.12), cy + s * (r_out - 0.12), 0), a - math.pi / 2)
        else: drape(rnd.uniform(0.7, 0.95), -0.55, 0.35, 0.62, m, 0.5, (cx + c * (rs - 0.05), cy + s * (rs - 0.05), 0), a - math.pi / 2)

def tint_model(lib_name, cloth, wood=(0.25, 0.14, 0.08)):
    for o in bpy.data.collections[lib_name].all_objects:
        for slot in getattr(o, 'material_slots', []):
            m = slot.material
            if not m or not m.use_nodes or m.get('tinted'): continue
            b = next((n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
            if not b: continue
            inp = b.inputs['Base Color']; mix = m.node_tree.nodes.new('ShaderNodeMixRGB'); mix.blend_type = 'MULTIPLY'; mix.inputs[0].default_value = 1
            if inp.is_linked: m.node_tree.links.new(inp.links[0].from_socket, mix.inputs[1])
            else: mix.inputs[1].default_value = inp.default_value
            w = 'leg' in m.name.lower() or 'wood' in m.name.lower()
            mix.inputs[2].default_value = (*(wood if w else cloth), 1); m.node_tree.links.new(mix.outputs[0], inp); m['tinted'] = 1

def face_rot(dx, dy): return math.atan2(dx, -dy)

def build():
    floor = pbr('wood_floor_worn', 'materials', (0.34, 0.23, 0.15), 0.8, 1.0)
    plaster = pbr('clay_plaster', 'materials', (0.42, 0.31, 0.21), 1.0, 1.4)
    boards = pbr('weathered_brown_planks', 'materials', (0.3, 0.2, 0.13), 0.9)
    beam = pbr('rough_wood', 'materials', (0.2, 0.13, 0.08), 0.9)
    stone = pbr('rustic_stone_wall', 'materials', (0.5, 0.45, 0.39), 1.0, 1.6)
    wood = pbr('wood_cabinet_worn_long', 'materials', (0.36, 0.23, 0.14), 0.75)
    trim = pbr('dark_wooden_planks', 'materials', (0.34, 0.22, 0.14), 0.9)
    rug = tex_mat('rug', A('assets', 'rooms', 'cellar', 'rug_diff.jpg'), rough=0.95, tint=(0.8, 0.72, 0.68))
    velvet = flat('sofa velvet', (0.075, 0.052, 0.03), 0.85)
    kilim = [tex_mat('kilim cushion ' + r, A('assets', 'rooms', r, 'rug_diff.jpg'), rough=0.9, tint=(0.85, 0.75, 0.7)) for r in ('cellar', 'hallway', 'redroom', 'bedroom')]
    cush = kilim + [flat('cushion burgundy', (0.17, 0.035, 0.03), 0.9), flat('cushion rose', (0.3, 0.12, 0.1), 0.9), flat('cushion moss', (0.1, 0.11, 0.05), 0.9),
                    flat('cushion ochre', (0.3, 0.17, 0.05), 0.9)]
    throws = [flat('throw burgundy', (0.15, 0.03, 0.025), 0.95), kilim[2], flat('throw rose', (0.26, 0.1, 0.08), 0.95), kilim[0], flat('throw knit', (0.32, 0.25, 0.18), 1.0),
              kilim[3], flat('throw plum', (0.1, 0.035, 0.04), 0.95), kilim[1]]
    brass = flat('brass', (0.7, 0.48, 0.22), 0.35, 1.0); iron = flat('iron', (0.02, 0.018, 0.016), 0.7, 0.2); office.BRASS = brass
    shade_m = flat('lamp shade', (0.95, 0.75, 0.5), 0.8, emit=(1.0, 0.65, 0.35), strength=2.5)
    frame = flat('window frame', (0.12, 0.07, 0.035), 0.55); glass = flat('glass', (0.95, 0.97, 0.98), 0.02, transmission=1.0)
    wax = flat('wax', (0.92, 0.88, 0.78), 0.45); log = flat('living log', (0.03, 0.018, 0.01), 0.95); soot = flat('soot', (0.012, 0.01, 0.008), 0.95)
    flame = flat('flame', (1, 0.35, 0.05), 1, emit=(1.0, 0.26, 0.02), strength=0.5)
    fairy = flat('fairy bulb', (1, 0.8, 0.5), 1, emit=(1.0, 0.7, 0.35), strength=22)
    leather = flat('pouf leather', (0.09, 0.045, 0.022), 0.45); legs = flat('sofa feet', (0.06, 0.035, 0.02), 0.5)
    ivy = mat_alpha('ivy', A('assets', 'rooms', 'kitchen', 'ivy.png'))
    petals = [flat('petal white', (0.95, 0.92, 0.88), 0.6), flat('petal cream', (0.95, 0.85, 0.65), 0.6), flat('petal rust', (0.7, 0.3, 0.15), 0.6), flat('petal yellow', (0.9, 0.7, 0.2), 0.6)]
    bookm = [flat('book ' + n, c, 0.6) for n, c in (('red', (0.3, 0.05, 0.03)), ('brown', (0.22, 0.12, 0.06)), ('green', (0.08, 0.14, 0.07)), ('tan', (0.45, 0.32, 0.18)),
                                                  ('navy', (0.05, 0.07, 0.14)), ('maroon', (0.2, 0.04, 0.05)), ('cream', (0.55, 0.48, 0.36)), ('black', (0.03, 0.03, 0.03)))]
    # ------------------------------------------------------------ shell: the many-sided plan, plank floor, walls, the curving vault
    box('floor', -RW - 0.5, RW + 0.5, -L - 0.5, 0.5, -0.12, 0.0, floor, 2.4)
    n = len(PLAN); walls = []
    for i in range(n):
        (ax, ay), (bx, by) = PLAN[i], PLAN[(i + 1) % n]
        ln = math.hypot(bx - ax, by - ay); rot = math.atan2(by - ay, bx - ax)
        w = box('wall', -ln / 2 - 0.35, ln / 2 + 0.35, -0.0, 0.35, 0.0, WALL_H + 0.6, plaster, 1.8)
        walls.append((w, ((ax + bx) / 2, (ay + by) / 2), rot, ln))
    # vault: a height field over the plan, z rising from the wall top to the apex with the distance from the walls
    st = 0.2; nx, ny = int(2 * RW / st) + 2, int(L / st) + 2
    bm = bmesh.new(); grid = [[bm.verts.new((-RW - 0.2 + i * st, 0.2 - j * st, 0)) for i in range(nx + 1)] for j in range(ny + 1)]
    for row in grid:
        for v in row: v.co.z = ceil_z(v.co.x, v.co.y)
    for j in range(ny):
        for i in range(nx): bm.faces.new((grid[j][i], grid[j + 1][i], grid[j + 1][i + 1], grid[j][i + 1]))
    vault = obj_from_bm('vault', bm, boards, True); box_uv(vault, 2.0)
    for p in vault.data.polygons: p.use_smooth = True
    s = vault.modifiers.new('s', 'SOLIDIFY'); s.thickness = 0.15; s.offset = 1
    # heavy ribs across the room (down the walls as posts where nothing stands against them), a ridge beam, wall plates
    fb = bmesh.new(); RIBS = [-0.6 - k * 1.15 for k in range(13)]
    for k, y in enumerate(RIBS):
        xs = [x * 0.1 for x in range(-50, 51) if dist_in(x * 0.1, y) > 0.12]
        if len(xs) < 4: continue
        pts = [(x, y, ceil_z(x, y) - 0.15) for x in xs]
        x0, x1 = xs[0], xs[-1]
        free = lambda x: not ((x < 0 and -6.95 < y < -4.0) or (x < 0 and -10.6 < y < -7.9) or (x > 0 and FY - 2.3 < y < FY + 2.3) or y > -4.1)
        if free(x0): pts.insert(0, (x0, y, 0.0))
        if free(x1): pts.append((x1, y, 0.0))
        sweep3d('rib', pts, 0.26, 0.3, beam)
        if k % 2 == 0:
            for (x, _, z) in pts[2:-2:3]:
                if z > 0.5: bmesh.ops.create_icosphere(fb, subdivisions=1, radius=0.017, matrix=Matrix.Translation((x, y - 0.15, z - 0.17)))
    sweep3d('ridge beam', [(0.0, y * 0.25, ceil_z(0.0, y * 0.25) - 0.17) for y in range(-1, int(-L * 4) + 1, -1)], 0.3, 0.3, beam)
    for xx in (-1.7, 1.7):                                               # two strings of fairy lights hung along the vault, sagging between ribs
        for k in range(0, int(L / 0.32)):
            y = -0.4 - k * 0.32
            if dist_in(xx, y) < 0.5: continue
            sag = 0.18 * abs(math.sin(math.pi * ((y + 0.6) % 1.15) / 1.15))
            bmesh.ops.create_icosphere(fb, subdivisions=1, radius=0.016, matrix=Matrix.Translation((xx, y, ceil_z(xx, y) - 0.3 - sag)))
    obj_from_bm('fairy lights', fb, fairy, True)
    for (x, y) in ((-1.7, -3.0), (1.7, -3.0), (-1.7, -8.0), (1.7, -8.0), (-1.7, -12.0), (1.7, -12.0)): light((x, y, ceil_z(x, y) - 0.5), 12, (1.0, 0.7, 0.38), radius=0.3)
    for (ax, ay) in PLAN:                                                # a heavy post in every corner of the plan
        box('corner post', ax - 0.16, ax + 0.16, ay - 0.16, ay + 0.16, 0.0, WALL_H + 0.1, beam, 1.2)
    # ------------------------------------------------------------ three arched windows around the curved back, window seats under them
    WW, WRH, WZ = 1.45, 1.05, 0.72; t = 0.08
    for wi in (7, 0, 1):                                                 # back-left diagonal, back wall, back-right diagonal
        w, (mx, my), rot, ln = walls[wi]
        cut(w, arch_cutter_y(0.0, WW, WRH, WZ, -0.5, 0.9)); box_uv(w, 1.8)
        gw = group((mx, my, 0), rot); kid(w, gw)
        g = group((0, 0.18, WZ)); kid(g, gw)
        for x0, x1, z0, z1 in ((-WW / 2, -WW / 2 + t, 0, WRH), (WW / 2 - t, WW / 2, 0, WRH), (-WW / 2, WW / 2, 0, t)): kid(box('win frame', x0, x1, -0.05, 0.05, z0, z1, frame, 1.0), g)
        bpy.ops.mesh.primitive_torus_add(major_radius=WW / 2 - t / 2, minor_radius=t / 2, major_segments=48, minor_segments=8, location=(0, 0, WRH), rotation=(math.pi / 2, 0, 0))
        o = bpy.context.active_object; o.data.materials.append(frame)
        b2 = bmesh.new(); b2.from_mesh(o.data); bmesh.ops.delete(b2, geom=[v for v in b2.verts if v.co.y < -t * 0.4], context='VERTS'); b2.to_mesh(o.data); b2.free(); kid(o, g)
        for x in (-WW / 4, 0.0, WW / 4): kid(box('mullion', x - 0.02, x + 0.02, -0.035, 0.035, t, WRH + math.sqrt(max(0, (WW / 2) ** 2 - x * x)) - 0.07, frame, 1.0), g)
        for z in (WRH * 0.45, WRH): kid(box('transom', -WW / 2 + t, WW / 2 - t, -0.035, 0.035, z - 0.02, z + 0.02, frame, 1.0), g)
        bm = bmesh.new(); vs = [bm.verts.new((-WW / 2 + t, 0, 0.05)), bm.verts.new((WW / 2 - t, 0, 0.05))]
        for i in range(33): a_ = i / 32 * math.pi; vs.append(bm.verts.new((math.cos(a_) * (WW / 2 - t), 0, WRH + math.sin(a_) * (WW / 2 - t))))
        bm.faces.new(vs); kid(obj_from_bm('glass', bm, glass), g)
        g2 = group((0, -0.02, WZ)); kid(g2, gw); stone_arch(g2, WW, WRH, 0.3, beam, 0.15, half=True)
        a = light((0, 1.8, WZ + 1.1), 320, (0.88, 0.93, 1.0), kind='AREA'); a.data.size = WW; a.rotation_euler = (math.radians(-90), 0, 0); kid(a, gw)
        bm = bmesh.new(); bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=1); bmesh.ops.scale(bm, vec=(11, 4.5, 1), verts=bm.verts)
        bmesh.ops.rotate(bm, verts=bm.verts, matrix=Matrix.Rotation(math.radians(90), 4, 'X')); bmesh.ops.translate(bm, vec=(0, 9, 2.4), verts=bm.verts)
        v = obj_from_bm('valley view', bm, image_mat('view', A('assets', 'rooms', 'kitchen', 'view.jpg'), 0.9)); kid(v, gw); uvl = v.data.uv_layers.new()
        u0 = {7: 0.25, 0: 0.5, 1: 0.75}[wi]
        for i, l in enumerate(uvl.data): co = v.data.vertices[v.data.loops[i].vertex_index].co; l.uv = (co.x / 44 + u0, (co.z - 2.4) / 9 * 0.9 + 0.5)
        kid(box('window seat', -ln / 2 + 0.25, ln / 2 - 0.25, -0.62, 0.0, 0.0, 0.46, wood, 1.0, 0.01), gw)
        for k in range(3): x = -ln / 2 + 0.6 + k * (ln - 1.2) / 2; kid(box('seat panel', x - 0.5, x + 0.5, -0.64, -0.62, 0.08, 0.38, trim, 1.0), gw)
        kid(pillow(0.0, -0.31, 0.53, ln - 0.6, 0.6, 0.13, flat('seat cushion', (0.2, 0.12, 0.07), 0.9)), gw)
        for k in range(5):
            p = kid(pillow(-ln / 2 + 0.75 + k * (ln - 1.5) / 4, -0.12, 0.8, 0.46, 0.14, 0.42, rnd.choice(cush)), gw); p.rotation_euler = (math.radians(12), 0, rnd.uniform(-0.1, 0.1))
        p_ = kid(model('potted_plant_04', (WW / 2 + 0.35, -0.25, 0.46), 0, height=0.4), gw)
        for sx in (-1, 1): kid(model('wooden_candlestick', (sx * (WW / 2 - 0.1), -0.1, WZ), 0, height=0.22), gw) if os.path.exists(A('assets', 'models', 'wooden_candlestick.glb')) else None
    for wi in range(n):
        if wi not in (7, 0, 1):
            w, (mx, my), rot, ln = walls[wi]; gw = group((mx, my, 0), rot); kid(w, gw)
    # a small round table with candles in front of the back window seat
    cyl('round table top', 0.5, 0.05, (0, -1.6, 0.5), (0, 0, 0), wood, 40); cyl('round table pedestal', 0.08, 0.45, (0, -1.6, 0.25), (0, 0, 0), trim, 16)
    cyl('round table foot', 0.3, 0.04, (0, -1.6, 0.02), (0, 0, 0), trim, 24); candles_cluster(0.0, -1.6, 0.525, wax, 3, 1.0)
    # ------------------------------------------------------------ the great fieldstone fireplace in the right wall
    def fx(name, d0, d1, u0, u1, z0, z1, mat, bev=0.0): return box(name, RW - d1, RW - d0, FY + u0, FY + u1, z0, z1, mat, 1.0, bev)
    br = fx('chimney breast', 0.0, 0.65, -1.7, 1.7, 0.0, 4.4, stone)
    cut(br, [box('c', RW - 0.75, RW - 0.3, FY - 0.75, FY + 0.75, 0.45, 1.3, stone), cyl('c', 0.75, 0.6, (RW - 0.5, FY, 1.3), (0, math.pi / 2, 0), stone, 40)]); box_uv(br, 1.0)
    sr = fx('firebox surround', 0.6, 1.0, -1.55, 1.55, 0.0, 1.75, stone, 0.02)
    cut(sr, [box('c', RW - 1.2, RW - 0.3, FY - 0.75, FY + 0.75, 0.45, 1.3, stone), cyl('c', 0.75, 1.2, (RW - 0.8, FY, 1.3), (0, math.pi / 2, 0), stone, 40)]); box_uv(sr, 1.0)
    for k in range(13):                                                   # voussoirs: a ring of bigger stones round the arch
        a_ = math.pi * k / 12; box_ = box('voussoir', -0.12, 0.12, -0.11, 0.11, -0.13, 0.13, stone, 0.6, 0.02)
        box_.location = (RW - 1.02, FY + math.cos(a_) * 0.86, 1.3 + math.sin(a_) * 0.86); box_.rotation_euler = (a_ - math.pi / 2, 0, 0)
    fx('firebox back', 0.22, 0.3, -0.76, 0.76, 0.43, 2.1, soot); fx('firebox floor', 0.3, 1.01, -0.76, 0.76, 0.43, 0.46, soot)
    for su in (-1, 1): fx('firebox side', 0.3, 1.0, su * 0.75 - 0.01 * (1 - su), su * 0.75 + 0.01 * (1 + su), 0.45, 1.3, soot)
    fx('raised hearth', 0.6, 1.6, -2.4, 2.4, 0.0, 0.45, stone, 0.03)
    fx('mantel', 0.48, 1.25, -2.1, 2.1, 1.75, 2.0, beam, 0.02)
    for k in range(5): cyl('log', 0.075, 1.0, (RW - 0.62 + (k % 2) * 0.12, FY + (k - 2) * 0.03, 0.54 + (k // 2) * 0.12), (math.pi / 2, 0, (k - 2) * 0.22), log, 12)
    for dy, hh in ((-0.42, 0.5), (-0.3, 0.65), (-0.18, 0.8), (-0.05, 1.0), (0.08, 1.05), (0.2, 0.85), (0.32, 0.65), (0.44, 0.45)):
        b_ = bmesh.new(); bmesh.ops.create_cone(b_, cap_ends=True, segments=10, radius1=0.1, radius2=0.0, depth=0.36); f = obj_from_bm('flame', b_, flame, True)
        hh *= rnd.uniform(0.8, 1.2); f.location = (RW - 0.6 + rnd.uniform(-0.05, 0.05), FY + dy, 0.62 + 0.25 * hh); f.scale = (0.55, 1.0, hh * 1.5)
        f.rotation_euler = (rnd.uniform(-0.25, 0.25), rnd.uniform(-0.1, 0.1), 0)
    fx('ember bed', 0.45, 0.8, -0.55, 0.55, 0.46, 0.49, flat('embers', (0.15, 0.03, 0.01), 0.9, emit=(0.9, 0.12, 0.01), strength=0.3))
    light((RW - 2.0, FY, 1.0), 150, (1.0, 0.45, 0.15), radius=0.4); light((RW - 3.2, FY, 0.4), 50, (1.0, 0.5, 0.2), radius=0.3)
    for du in (-1.0, 1.0): fx('firedog', 1.05, 1.3, du * 0.6 - 0.03, du * 0.6 + 0.03, 0.45, 0.82, flat('iron', (0.02, 0.018, 0.016), 0.7, 0.2))
    model('fancy_picture_frame_01', (RW - 0.67, FY, 2.85), -math.pi / 2, width=1.35)
    for du in (-2.0, -1.65, 1.6, 1.95): candles_cluster(RW - 0.9, FY + du, 2.0, wax, 2, 1.3)
    model('brass_vase_02', (RW - 0.9, FY - 1.0, 2.0), 0, height=0.32); model('mantel_clock_01', (RW - 0.9, FY + 0.95, 2.0), -math.pi / 2, height=0.3)
    for k in range(10): leaf_cluster(ivy, RW - 0.95, FY - 2.05 + k * 0.455, 2.03, 10, 0.25, 0.75 if k in (0, 1, 8, 9) else 0.22)
    for du in (-2.0, 2.0): leaf_cluster(ivy, RW - 0.7, FY + du * 0.9, 3.1, 14, 0.3, 0.9)
    model('wicker_basket_01', (RW - 1.15, FY - 2.0, 0.45), 0, height=0.35); model('wooden_lantern_01', (RW - 1.1, FY + 1.95, 0.45), 0, height=0.42); light((RW - 1.1, FY + 1.95, 0.7), 14)
    candles_cluster(RW - 1.2, FY + 1.4, 0.45, wax, 3, 1.1)
    # ------------------------------------------------------------ the curved sofa round the octagonal table, armchairs, a pouf
    curved_sofa(T[0], T[1], 1.65, 2.75, math.radians(28), math.radians(242), velvet, cush, throws + throws[:4], legs)        # open toward the door and the fire
    for (x, y, d, wd) in ((3.4, -10.9, (-1.0, 0.55), 0.95), (2.7, -4.6, (-0.9, -1.0), 0.95)):
        model('ArmChair_01', (x, y, 0), face_rot(*d), width=wd)
    tint_model('lib_ArmChair_01', (0.12, 0.06, 0.03))
    model('side_table_01', (4.25, -11.3, 0), 0.3, height=0.55); candles_cluster(4.25, -11.3, 0.55, wax, 3, 1.0)
    cyl('pouf', 0.44, 0.3, (1.0, -10.3, 0.16), (0, 0, 0), leather, 32); pt = cyl('pouf top', 0.45, 0.14, (1.0, -10.3, 0.36), (0, 0, 0), leather, 40)
    bv = pt.modifiers.new('b', 'BEVEL'); bv.width = 0.06; bv.segments = 5
    drape(0.55, -0.48, 0.48, 0.44, kilim[1], 0.18, (0.85, -10.3, 0), 0.3)
    CX, CY = T
    cyl('coffee table top', 0.9, 0.09, (CX, CY, 0.46), (0, 0, math.pi / 8), wood, 8)
    cyl('coffee table apron', 0.82, 0.12, (CX, CY, 0.36), (0, 0, math.pi / 8), trim, 8)
    cyl('coffee table shelf', 0.72, 0.05, (CX, CY, 0.1), (0, 0, math.pi / 8), trim, 8)
    for k in range(8):
        a_ = k * math.pi / 4 + math.pi / 8; lx, ly = CX + math.cos(a_) * 0.74, CY + math.sin(a_) * 0.74
        box('coffee table leg', lx - 0.055, lx + 0.055, ly - 0.055, ly + 0.055, 0.0, 0.42, trim, 1.0, 0.01)
    TZ = 0.505
    model('ceramic_vase_02', (CX, CY, TZ), 0, height=0.2); bouquet(CX, CY, TZ + 0.2, petals, ivy, 26, 0.22)
    model('wooden_lantern_01', (CX + 0.5, CY - 0.25, TZ), 0, height=0.3); light((CX + 0.5, CY - 0.25, TZ + 0.15), 12)
    candles_cluster(CX - 0.45, CY + 0.35, TZ, wax, 3, 1.0); candles_cluster(CX + 0.35, CY + 0.45, TZ, wax, 2, 0.8); candles_cluster(CX - 0.1, CY - 0.55, TZ, wax, 2, 0.7)
    for k in range(3): office.BOOKS.append((CX - 0.45, CY - 0.3, TZ + 0.022 + k * 0.045, 0.3, 0.22, 0.042, [0, 3, 5][k]))
    model('tea_set_01', (CX + 0.2, CY + 0.15, TZ), 0.4, width=0.38); model('brass_goblets', (CX - 0.25, CY + 0.1, TZ), 0, height=0.15) if os.path.exists(A('assets', 'models', 'brass_goblets.glb')) else None
    for k in range(2): office.BOOKS.append((CX + 0.3, CY + 0.1, 0.15 + k * 0.05, 0.3, 0.22, 0.045, [1, 2][k]))
    # ------------------------------------------------------------ left wall: bookcases with lamps and plants, a console behind the sofa
    office.bookcase_run(-6.9, -4.15, -RW, 1, False, wood, top=2.45)
    for k in range(4): leaf_cluster(ivy, -RW + 0.3, -6.7 + k * 0.8, 2.6, 8, 0.25, 0.55)
    box('console', -RW + 0.05, -RW + 0.5, -10.5, -7.95, 0.78, 0.83, wood, 1.0, 0.01)
    for y in (-10.4, -8.05):
        for x in (-RW + 0.1, -RW + 0.45): box('console leg', x - 0.03, x + 0.03, y - 0.03, y + 0.03, 0.0, 0.78, wood, 1.0)
    lamp(-RW + 0.27, -10.05, 0.83, brass, shade_m, 0.45, 45); lamp(-RW + 0.27, -8.4, 0.83, brass, shade_m, 0.45, 45)
    model('potted_plant_02', (-RW + 0.27, -9.25, 0.83), 0.3, height=0.5)
    model('fancy_picture_frame_01', (-RW + 0.03, -9.25, 1.95), math.pi / 2, width=1.0)
    lamp(-RW + 0.5, -7.4, 0.0, brass, shade_m, 1.45, 45); model('potted_plant_01', (-RW + 0.5, -3.7, 0), 0.6, height=1.5)
    model('potted_plant_01', (RW - 0.5, -3.8, 0), 1.6, height=1.5); lamp(RW - 0.55, -10.6, 0.0, brass, shade_m, 1.45, 40)
    # ------------------------------------------------------------ the front: the door, a grandfather clock, a dresser
    fw, (mx, my), rot, ln = walls[4]
    for o in list(fw.children): pass
    d = box('door', 0.5, 1.9, -L - 0.32, -L - 0.25, 0.0, 2.3, trim, 0.8)
    for k in range(4): box('door batten', 0.58, 1.82, -L - 0.25, -L - 0.23, 0.3 + k * 0.52, 0.38 + k * 0.52, beam, 1.0)
    fwo = fw; fwo.parent = None; fwo.matrix_world = Matrix.Translation((mx, my, 0)) @ Matrix.Rotation(rot, 4, 'Z')
    bpy.context.view_layer.update(); bpy.context.view_layer.objects.active = fwo
    c1 = arch_cutter_y(1.2, 1.4, 1.6, 0.0, -L - 1, -L + 1)
    cut(fwo, c1)
    gd = group((1.2, -L, 0.0)); stone_arch(gd, 1.4, 1.6, 0.5, beam, 0.2, half=True)
    model('vintage_grandfather_clock_01', (-1.9, -L + 0.4, 0), math.pi, height=2.15)
    model('vintage_cabinet_01', (-RW + 1.25, -12.6, 0), face_rot(1.0, 0.7), height=1.6) if os.path.exists(A('assets', 'models', 'vintage_cabinet_01.glb')) else None
    model('potted_plant_02', (RW - 1.3, -12.7, 0), 0.2, height=0.9)
    # ------------------------------------------------------------ rug, chandeliers
    bm = bmesh.new(); bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=0.5); uvl = bm.loops.layers.uv.new()
    for f in bm.faces:
        for l in f.loops: l[uvl].uv = (l.vert.co.x + 0.5, l.vert.co.y + 0.5)
    o = obj_from_bm('rug', bm, rug); o.scale = (6.4, 7.6, 1); o.location = (T[0] + 0.4, T[1] + 0.2, 0.007); o.rotation_euler = (0, 0, math.radians(-3))
    candle_chandelier(T[0] + 0.2, T[1] + 0.3, 2.85, ceil_z(T[0], T[1]) - 0.2, iron, 1.0, 14); candle_chandelier(T[0] + 0.2, T[1] + 0.3, 2.3, 2.75, iron, 0.55, 8)
    candle_chandelier(0.0, -3.4, 2.75, ceil_z(0, -3.4) - 0.2, iron, 0.7, 10)
    blocks('books', office.BOOKS, bookm)
    w = bpy.data.worlds.new('w'); bpy.context.scene.world = w; w.use_nodes = True; w.node_tree.nodes['Background'].inputs[0].default_value = (0.4, 0.42, 0.45, 1); w.node_tree.nodes['Background'].inputs[1].default_value = 0.03
    for y in (-4.0, -9.0, -12.5):
        f = light((0, y, ceil_z(0, y) - 0.7), 35, (1.0, 0.68, 0.4), kind='AREA'); f.data.size = 3.0

def walk_rects():
    R = [(-2.6, 2.6, -14.0, -11.6),             # inside the door, in front of the sofa
         (-4.4, -3.5, -11.6, -3.6),             # behind the sofa along the left wall
         (1.6, 2.85, -11.6, -7.9),              # the open side of the sofa ring, by the pouf
         (0.4, 1.6, -9.6, -7.9),                # in to the coffee table
         (2.85, 3.35, -10.3, -5.1),             # along the front of the hearth
         (3.2, 4.4, -5.0, -3.6),
         (-3.9, 3.9, -3.6, -2.6),               # across the back
         (-2.1, -0.6, -2.6, -0.75), (0.6, 2.1, -2.6, -0.75)]   # either side of the little round table, up to the window seat
    return [[x0, x1, -y1, -y0] for x0, x1, y0, y1 in R]

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--render', default=''); ap.add_argument('--samples', type=int, default=96); ap.add_argument('--res', default='1600x900')
    ap.add_argument('--glb', default=''); ap.add_argument('--cam', default='main')
    a = ap.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
    bpy.ops.wm.read_factory_settings(use_empty=True); build()
    for o in bpy.context.scene.objects:
        if o.type == 'LIGHT' and hasattr(o, 'visible_camera'): o.visible_camera = False
        if o.type == 'LIGHT' and hasattr(o, 'visible_transmission'): o.visible_transmission = False
    sc = bpy.context.scene; sc.render.engine = 'CYCLES'; sc.cycles.device = 'CPU'; sc.cycles.samples = a.samples; sc.cycles.use_denoising = True; sc.cycles.max_bounces = 8
    sc.view_settings.view_transform = 'AgX'; sc.view_settings.look = 'AgX - Medium High Contrast'; sc.view_settings.exposure = 0.45
    w, h = map(int, a.res.split('x')); sc.render.resolution_x, sc.render.resolution_y = w, h
    x, y, z, tilt, head, lens = CAMS[a.cam] if a.cam in CAMS else map(float, a.cam.split(','))
    cam = bpy.data.objects.new('camera', bpy.data.cameras.new('camera')); sc.collection.objects.link(cam); sc.camera = cam
    cam.location = (x, y, z); cam.rotation_euler = (math.radians(tilt), 0, math.radians(head)); cam.data.lens = lens
    os.makedirs(K(), exist_ok=True); cfgp = K('room.json'); cfg = json.load(open(cfgp)) if os.path.exists(cfgp) else {}
    tints = {}
    for m in bpy.data.materials:
        if m.use_nodes:
            for n in m.node_tree.nodes:
                if n.type == 'MIX_RGB' and n.blend_type == 'MULTIPLY': tints[m.name] = [round(v, 3) for v in n.inputs[2].default_value[:3]]
    cfg.update(name='Living Room', glb='assets/rooms/living/living.glb', spawn=dict(x=1.2, z=L - 0.7, yaw=0.08), walk=walk_rects(), probe=False, tints=tints, floor='wood_floor_worn')
    cfg['lights'] = [{'x': RW - 2.0, 'y': 1.0, 'z': -FY, 'color': '#ff8a3a', 'power': 14, 'range': 8}, {'x': T[0], 'y': 2.8, 'z': -T[1], 'color': '#ffb877', 'power': 11, 'range': 8},
                     {'x': 0.0, 'y': 2.7, 'z': 3.4, 'color': '#ffb877', 'power': 8, 'range': 7}, {'x': 0.0, 'y': 1.8, 'z': 1.0, 'color': '#ffe8d0', 'power': 6, 'range': 6},
                     {'x': -RW + 0.4, 'y': 1.4, 'z': 9.2, 'color': '#ffb877', 'power': 5, 'range': 5}, {'x': 0.0, 'y': 3.4, 'z': 12.0, 'color': '#ffb877', 'power': 5, 'range': 7}]
    cfg['version'] = cfg.get('version', 1) + 1
    cfg.setdefault('exposure', 0.85); cfg.setdefault('wallBoost', 1.0); cfg.setdefault('maxFlameLights', 30); cfg.setdefault('flameColor', '#ffb877')
    json.dump(cfg, open(cfgp, 'w'), indent=1)
    if a.render: sc.render.filepath = os.path.abspath(a.render); bpy.ops.render.render(write_still=True)
    if a.glb:
        keep = ('plaster', 'planks', 'rough_wood', 'wood_floor', 'rustic_stone', 'view', 'ivy')
        for im in bpy.data.images:
            if im.size[0] > 512 and not any(k in im.name for k in keep): im.scale(512, 512)
        bpy.ops.object.select_all(action='DESELECT')
        for o in list(sc.objects):
            if o.type == 'EMPTY' and o.instance_type == 'COLLECTION': o.select_set(True)
        if any(o.select_get() for o in sc.objects): bpy.ops.object.duplicates_make_real()
        bpy.ops.export_scene.gltf(filepath=os.path.abspath(a.glb), export_format='GLB', export_lights=False, export_cameras=False, export_apply=True, export_image_format='AUTO')

if __name__ == '__main__':
    main()
