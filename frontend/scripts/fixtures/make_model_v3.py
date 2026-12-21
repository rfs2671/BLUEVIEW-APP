"""Make plan_tools_model_v3.glb: an INVENTED three-storey building that follows the 3D model contract.

Not a real project: every number here is made up. It exists so the mount smoke and the model look can open a model that
holds the newer kinds (windows, doors with an open leaf, openings, lighter "unproven" walls, printed room names, a stair
run) and check what the viewer says about them against the file itself.

    python scripts/fixtures/make_model_v3.py            # rewrites plan_tools_model_v3.glb next to this file

The contract (from the model builder): node extras keep the old fields; wall.status is typed | untyped | unproven | window;
kind "door" (width_in, swing "drawn", height_status, sheet, level) and kind "opening" (width_in); materials wall, wall_untyped,
wall_read, window, door, opening, area, stair, stair_treads. X is east, Y is up, Z is south; units are feet.
"""
import json
import os
import struct

HERE = os.path.dirname(os.path.abspath(__file__))
FLOORS = [('FLOOR_1', 0.0, 'A-101.00'), ('FLOOR_2', 10.0, 'A-102.00'), ('FLOOR_3', 20.0, 'A-103.00')]
H = 10.0
MATS = {
    'wall': [0.62, 0.62, 0.66, 1.0], 'wall_untyped': [0.8, 0.8, 0.8, 1.0], 'wall_read': [0.92, 0.9, 0.84, 1.0],
    'window': [0.55, 0.78, 0.95, 0.5], 'door': [0.9, 0.35, 0.05, 1.0], 'opening': [0.95, 0.76, 0.2, 1.0],
    'area': [0.55, 0.8, 0.95, 0.45], 'stair': [0.5, 0.3, 0.12, 0.45], 'stair_treads': [0.18, 0.1, 0.04, 1.0],
    'column': [0.6, 0.62, 0.66, 1.0], 'joist_bay': [0.95, 0.85, 0.2, 0.6],
}
MAT_ORDER = list(MATS)


def box(x0, y0, z0, x1, y1, z1):
    """A closed box: 24 vertices (flat normals), 36 indices."""
    x0, x1 = min(x0, x1), max(x0, x1)
    y0, y1 = min(y0, y1), max(y0, y1)
    z0, z1 = min(z0, z1), max(z0, z1)
    faces = [
        ((0, 0, 1), [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]),
        ((0, 0, -1), [(x1, y0, z0), (x0, y0, z0), (x0, y1, z0), (x1, y1, z0)]),
        ((1, 0, 0), [(x1, y0, z1), (x1, y0, z0), (x1, y1, z0), (x1, y1, z1)]),
        ((-1, 0, 0), [(x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0)]),
        ((0, 1, 0), [(x0, y1, z1), (x1, y1, z1), (x1, y1, z0), (x0, y1, z0)]),
        ((0, -1, 0), [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)]),
    ]
    pos, nrm, idx = [], [], []
    for n, vs in faces:
        b = len(pos)
        pos += vs
        nrm += [n] * 4
        idx += [b, b + 1, b + 2, b, b + 2, b + 3]
    return pos, nrm, idx


def merge(boxes):
    pos, nrm, idx = [], [], []
    for p, n, i in boxes:
        base = len(pos)
        pos += p
        nrm += n
        idx += [base + j for j in i]
    return pos, nrm, idx


def build():
    elems = []   # (name, material, box, extras)

    def add(kind, mat, bx, level, sheet, **extra):
        ex = {'id': f'{kind}:{level}:{len(elems)}', 'kind': kind, 'class': kind, 'track': 'post_co', 'sheet': sheet, 'level': level,
              'height_confirmed': False}
        ex.update(extra)
        elems.append((f'{kind} | {sheet} | {level} | {ex.get("status", "")}', mat, bx, ex))

    for level, y, sheet in FLOORS:
        def wall(x0, z0, x1, z1, status='typed', t=0.5, y0=0.0, y1=H, mat=None, **kw):
            m = mat or {'typed': 'wall', 'untyped': 'wall_untyped', 'unproven': 'wall_read', 'window': 'window'}[status]
            add('wall', m, box(x0 - t / 2 if x0 == x1 else x0, y + y0, z0 - t / 2 if z0 == z1 else z0,
                               x1 + t / 2 if x0 == x1 else x1, y + y1, z1 + t / 2 if z0 == z1 else z1),
                level, sheet, status=status, height_status='drawn level to level - height not confirmed',
                label=f'{status} wall', wall_type=kw.get('wall_type'), tag=None, z_bottom=y + y0, z_top=y + y1)

        # south wall: solid, window, solid, window, solid, a door gap (28..31), solid
        wall(0, 40, 8, 40, wall_type='W1')
        wall(8, 40, 12, 40, 'window', y0=3.0, y1=7.0)
        wall(12, 40, 20, 40, wall_type='W1')
        wall(20, 40, 24, 40, 'window', y0=3.0, y1=7.0)
        wall(24, 40, 28, 40, wall_type='W1')
        add('door', 'door', box(28, y, 37, 28.2, y + 6.7, 40), level, sheet, status='drawn', width_in=36, swing='drawn',
            height_status='drawn level to level - height not confirmed', label='door', tag=None)
        wall(31, 40, 60, 40, wall_type='W1')
        # north wall: some of it read from the drawing but its length is not confirmed (lighter)
        wall(0, 0, 22, 0, wall_type='W1')
        wall(22, 0, 40, 0, 'unproven')
        wall(40, 0, 60, 0, wall_type='W1')
        # east and west
        wall(0, 0, 0, 40, wall_type='W1')
        wall(60, 0, 60, 40, wall_type='W1')
        # a partition at x=30 with a door gap (18..21) and an opening (30..34)
        wall(30, 0, 30, 18, 'untyped')
        add('door', 'door', box(30, y, 18, 33, y + 6.7, 18.2), level, sheet, status='drawn', width_in=34, swing='drawn',
            height_status='drawn level to level - height not confirmed', label='door', tag=None)
        wall(30, 21, 30, 30, 'untyped')
        add('opening', 'opening', box(29.8, y, 30, 30.2, y + 0.2, 34), level, sheet, status='drawn', width_in=48,
            height_status='drawn at the floor line - no head height drawn', label='opening', tag=None)
        wall(30, 34, 30, 40, 'untyped')
        # a lighter partition
        wall(30, 20, 60, 20, 'unproven', t=0.4)
        # printed room names (a box where the label sits, not the room)
        for tag, x, z in [('1A', 12.0, 10.0), ('1B', 45.0, 10.0), ('1C', 15.0, 30.0)]:
            add('area label', 'area', box(x - 1.5, y, z - 0.6, x + 1.5, y + 0.05, z + 0.6), level, sheet, status='agrees',
                label=f'area {tag}', tag=tag, height_status="the printed label's box at the floor line - not the room's outline")
        # the same room name printed over and over (hidden by default: a person looks for the apartment), and one printed once
        for nm, x, z in [('BATHROOM', 5.0, 8.0), ('BATHROOM', 20.0, 8.0), ('BATHROOM', 52.0, 8.0), ('KITCHENETTE', 8.0, 32.0), ('KITCHENETTE', 40.0, 32.0)]:
            add('area label', 'area', box(x - 1.5, y, z - 0.6, x + 1.5, y + 0.05, z + 0.6), level, sheet, status='agrees', label=f'area {nm}',
                tag=None, height_status="the printed label's box at the floor line - not the room's outline")
        # the apartment names the plan prints (one part per printed APT box); the typical plan's box reads "2M,3M"
        if level == 'FLOOR_1':
            for nm, x, z in [('1A', 12.0, 10.0), ('1B', 45.0, 10.0), ('1C', 15.0, 30.0)]:
                add('apartment label', 'area', box(x - 2, y, z - 1, x + 2, y + 0.05, z + 1), level, sheet, status='read', label=nm, tag=None,
                    height_status="the printed box at the floor line - not the apartment's outline")
        else:
            add('apartment label', 'area', box(18, y, 18, 22, y + 0.05, 20), level, sheet, status='read', label='2M,3M', tag=None,
                height_status="the printed box at the floor line - not the apartment's outline")
        # structure: floor framing and a beam (muted until asked for)
        add('joist bay', 'joist_bay', box(33, y, 3, 58, y + 0.4, 17), level, sheet, status='read', label='joist bay', tag=None)
        # concrete columns in the parking area of the first floor
        if level == 'FLOOR_1':
            for i, (x, z) in enumerate([(4, 4), (14, 4), (24, 4), (4, 14), (14, 14), (24, 14)]):
                add('column', 'column', box(x, y, z, x + 1.2, y + H, z + 1.2), level, sheet, status='read', label=f'column {i + 1}', tag=None)
        add('area label', 'area', box(46.0, y, 29.0, 50.0, y + 0.05, 30.2), level, sheet, status='refused', label='area MECHANICAL ROOM',
            tag=None, height_status="the printed label's box at the floor line - not the room's outline")
    # the stair run: one stair, a shaft on each of the first two floors, tread lines on the lower floor of each
    for i, (level, y, sheet) in enumerate(FLOORS[:2]):
        to = FLOORS[i + 1][0]
        common = dict(stair_no=1, level_to=to, stair_id=None, run_from='FLOOR_1', run_to='FLOOR_3')
        add('stair', 'stair', box(50, y, 3, 58, y + H, 12), level, sheet, status='proven', label='stair 1', printed_name='stair',
            outline_read=True, read_text='outline and 8 treads read on A-101.00; same stair on A-102.00',
            run_sheets=['A-101.00', 'A-102.00', 'A-103.00'], **common)
        # the tread lines are ONE part (the plan draws them together), made of eight thin boxes
        add('stair treads', 'stair_treads', merge([box(50.2, y + 0.02, 3.5 + k * 1.0, 57.8, y + 0.08, 3.6 + k * 1.0) for k in range(8)]),
            level, sheet, status='proven', label='stair 1 treads', tread_lines=8, **common)
    return elems


def glb(elems):
    bin_ = bytearray()
    views, accs, meshes, nodes = [], [], [], []

    def push(data, target, count, ctype, atype, extra=None):
        while len(bin_) % 4:
            bin_.append(0)
        off = len(bin_)
        bin_.extend(data)
        views.append({'buffer': 0, 'byteOffset': off, 'byteLength': len(data), 'target': target})
        a = {'bufferView': len(views) - 1, 'componentType': ctype, 'count': count, 'type': atype}
        a.update(extra or {})
        accs.append(a)
        return len(accs) - 1

    for name, mat, bx, ex in elems:
        pos, nrm, idx = bx
        flat = [c for v in pos for c in v]
        pa = push(struct.pack(f'<{len(flat)}f', *flat), 34962, len(pos), 5126, 'VEC3',
                  {'min': [min(v[i] for v in pos) for i in range(3)], 'max': [max(v[i] for v in pos) for i in range(3)]})
        nf = [c for v in nrm for c in v]
        na = push(struct.pack(f'<{len(nf)}f', *nf), 34962, len(nrm), 5126, 'VEC3')
        ia = push(struct.pack(f'<{len(idx)}H', *idx), 34963, len(idx), 5123, 'SCALAR')
        meshes.append({'name': name, 'primitives': [{'attributes': {'POSITION': pa, 'NORMAL': na}, 'indices': ia, 'material': MAT_ORDER.index(mat)}]})
        nodes.append({'name': name, 'mesh': len(meshes) - 1, 'extras': ex})
    root = {'name': 'model_post_co', 'extras': {'track': 'post_co', 'units': 'feet (1 scene unit = 1 ft)', 'model_version': 4,
                                               'heights_basis': 'INVENTED fixture: floors at 0, 10 and 20 ft'}}
    nodes.append(root)
    mats = []
    for n in MAT_ORDER:
        c = MATS[n]
        m = {'name': n, 'pbrMetallicRoughness': {'baseColorFactor': c, 'metallicFactor': 0.0, 'roughnessFactor': 0.9}}
        if c[3] < 1.0:
            m['alphaMode'] = 'BLEND'
        mats.append(m)
    doc = {'asset': {'version': '2.0', 'generator': 'make_model_v3.py (invented fixture)'}, 'scene': 0,
           'scenes': [{'nodes': list(range(len(nodes)))}], 'nodes': nodes, 'meshes': meshes, 'materials': mats,
           'accessors': accs, 'bufferViews': views, 'buffers': [{'byteLength': len(bin_)}]}
    js = json.dumps(doc, separators=(',', ':')).encode()
    js += b' ' * (-len(js) % 4)
    while len(bin_) % 4:
        bin_.append(0)
    total = 12 + 8 + len(js) + 8 + len(bin_)
    return struct.pack('<4sII', b'glTF', 2, total) + struct.pack('<I4s', len(js), b'JSON') + js + struct.pack('<I4s', len(bin_), b'BIN\0') + bytes(bin_)


if __name__ == '__main__':
    elems = build()
    out = os.path.join(HERE, 'plan_tools_model_v3.glb')
    with open(out, 'wb') as f:
        f.write(glb(elems))
    kinds = {}
    for _, _, _, ex in elems:
        k = ex['kind'] + (':' + ex['status'] if ex['kind'] == 'wall' else '')
        kinds[k] = kinds.get(k, 0) + 1
    print(out, len(elems), 'parts', kinds)
