"""Small mesh I/O used by the blender-bridge scripts. No extra packages.

Units are millimetres everywhere: 1 Blender unit = 1 mm (scene scale_length 0.001),
the same as concept-3d's export_parts.py.

  read_stl(path)            -> (verts list[(x,y,z)], tris list[(a,b,c)])   binary or ASCII
  write_stl(path, verts, tris, name)
  write_3mf(path, objects)  objects = [(name, verts, tris), ...]  unit millimeter
"""
import struct, zipfile


def read_stl(path):
    with open(path, "rb") as f:
        data = f.read()
    verts, tris, index = [], [], {}

    def vid(p):
        key = (round(p[0], 5), round(p[1], 5), round(p[2], 5))
        i = index.get(key)
        if i is None:
            i = index[key] = len(verts)
            verts.append(key)
        return i

    binary = len(data) >= 84 and 84 + 50 * struct.unpack("<I", data[80:84])[0] == len(data)
    if binary:
        n = struct.unpack("<I", data[80:84])[0]
        for k in range(n):
            o = 84 + 50 * k + 12
            v = struct.unpack("<9f", data[o:o + 36])
            tris.append((vid(v[0:3]), vid(v[3:6]), vid(v[6:9])))
    else:
        pts = []
        for line in data.decode("utf8", "replace").splitlines():
            line = line.strip()
            if line.startswith("vertex"):
                pts.append(tuple(float(x) for x in line.split()[1:4]))
                if len(pts) == 3:
                    tris.append(tuple(vid(p) for p in pts)); pts = []
    tris = [t for t in tris if len(set(t)) == 3]
    return verts, tris


def _normal(a, b, c):
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    l = (nx * nx + ny * ny + nz * nz) ** 0.5 or 1.0
    return nx / l, ny / l, nz / l


def write_stl(path, verts, tris, name="part"):
    with open(path, "wb") as f:
        f.write(name.encode()[:80].ljust(80, b" "))
        f.write(struct.pack("<I", len(tris)))
        for t in tris:
            a, b, c = (verts[i] for i in t)
            f.write(struct.pack("<12fH", *_normal(a, b, c), *a, *b, *c, 0))


def write_3mf(path, objects):
    """objects: list of (name, verts, tris). One build item per object, unit millimetre."""
    parts = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">',
             "<resources>"]
    for k, (name, verts, tris) in enumerate(objects, start=1):
        parts.append(f'<object id="{k}" name="{name}" type="model"><mesh><vertices>')
        parts.extend(f'<vertex x="{x:.4f}" y="{y:.4f}" z="{z:.4f}"/>' for x, y, z in verts)
        parts.append("</vertices><triangles>")
        parts.extend(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in tris)
        parts.append("</triangles></mesh></object>")
    parts.append("</resources><build>")
    parts.extend(f'<item objectid="{k}"/>' for k in range(1, len(objects) + 1))
    parts.append("</build></model>")
    ct = ('<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels)
        z.writestr("3D/3dmodel.model", "\n".join(parts))


def blender_mesh_data(obj):
    """World-space triangles of a Blender mesh object (modifiers applied)."""
    import bpy, bmesh
    dg = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    bm = bmesh.new(); bm.from_mesh(me); bmesh.ops.triangulate(bm, faces=bm.faces[:])
    mw = obj.matrix_world
    verts = [tuple(mw @ v.co) for v in bm.verts]
    bm.verts.index_update()
    tris = [tuple(v.index for v in f.verts) for f in bm.faces]
    bm.free(); ev.to_mesh_clear()
    return verts, tris
