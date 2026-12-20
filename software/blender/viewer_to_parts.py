"""Mode 2, step 0: get the real assembled parts out of a concept-3d presentation page.

A concept-3d page (like the Robot Arm's hardware/viewer/vb11.html) carries every part as a real mesh inside a
`const DATA = {...}` block: each part has an id, a kinematic group ("g"), a material, an "hw" flag (servo, horn,
screw) and its triangles in that group's own frame. This script writes one STL per part, moved to where it sits
on the assembled product at the zero pose (every joint at 0), in the rig's frame, plus parts.json for build_rig.py.

The rig JSON says how to read the page, in a "parts_from" block:
  "parts_from": {
    "viewer": "hardware/viewer/page.html",   # inside the project repo (--repo), or pass --viewer
    "frame": "data_x_front",          # page frame: Z up, front along +X.  Rig frame: Z up, front along -Y.
    "groups": {"base": null, "tt": "J1", "sh": "J2", ...},     # page group -> rig joint (null = not moving)
    "offsets": {"jl": [0, 13.5, 28]}  # extra offset from the joint's origin, rig frame, for groups that are not
  }                                   # at a joint origin (the jaws hang off the head)

Run:  python viewer_to_parts.py --rig rig.json --repo <project repo> --out parts/
Then: python build_rig.py --rig rig.json --parts parts/parts.json --out arm_rig.blend

Every part keeps its page id as its file name, so a part can be swapped for a re-sculpted one by replacing its STL.
"""
import argparse, base64, json, os, struct, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from meshio_mm import write_stl  # noqa: E402

FRAMES = {
    # page (x, y, z) -> rig (x, y, z)
    "data_x_front": lambda x, y, z: (y, -x, z),    # turn -90 deg about Z: page +X (front) becomes rig -Y (front)
    "same": lambda x, y, z: (x, y, z),
}


def read_data(path):
    s = open(path, encoding="utf8").read()
    key = "const DATA = "
    i = s.find(key)
    if i < 0:
        raise SystemExit(f"{path}: no 'const DATA = ' block. Is this a concept-3d presentation page?")
    i += len(key)
    depth, k, in_str, esc = 0, i, False, False
    while k < len(s):                                  # find the end of the JSON object, ignoring braces in strings
        c = s[k]
        if in_str:
            esc = (c == "\\" and not esc)
            if c == '"' and not esc:
                in_str = False
        elif c == '"':
            in_str = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                break
        k += 1
    return json.loads(s[i:k + 1])


def decode(p):
    pos = base64.b64decode(p["pos"]); idx = base64.b64decode(p["idx"])
    v = struct.unpack(f"<{len(pos) // 4}f", pos)
    verts = [v[n:n + 3] for n in range(0, len(v), 3)]
    fmt = "I" if p.get("i32") else "H"
    ii = struct.unpack(f"<{len(idx) // struct.calcsize(fmt)}{fmt}", idx)
    tris = [ii[n:n + 3] for n in range(0, len(ii), 3)]
    return verts, tris


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rig", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--viewer", help="page path (default: parts_from.viewer inside --repo)")
    ap.add_argument("--repo", help="project repo folder; parts_from.viewer is read from inside it")
    ap.add_argument("--skip-hw", action="store_true", help="leave out servos, horns and screws")
    a = ap.parse_args()
    rig = json.load(open(a.rig))
    pf = rig.get("parts_from")
    if not pf:
        raise SystemExit("The rig has no 'parts_from' block (see this script's docstring).")
    if not (a.viewer or a.repo):
        raise SystemExit("Pass --repo <project repo> or --viewer <page.html>.")
    viewer = a.viewer or os.path.join(a.repo, pf["viewer"])
    data = read_data(viewer)
    to_rig = FRAMES[pf.get("frame", "same")]
    joints = {j["id"]: j for j in rig["joints"]}
    groups, offsets = pf["groups"], pf.get("offsets", {})
    os.makedirs(a.out, exist_ok=True)
    listing, missing = [], set()
    for p in data["parts"]:
        if a.skip_hw and p.get("hw"):
            continue
        g = p["g"]
        if g not in groups:
            missing.add(g); continue
        jid = groups[g]
        origin = list(joints[jid]["origin"]) if jid else [0.0, 0.0, 0.0]
        off = offsets.get(g, [0, 0, 0])
        base = [origin[n] + off[n] for n in range(3)]
        verts, tris = decode(p)
        world = []
        for x, y, z in verts:
            rx, ry, rz = to_rig(x, y, z)
            world.append((rx + base[0], ry + base[1], rz + base[2]))
        fn = f"{p['id']}.stl"
        write_stl(os.path.join(a.out, fn), world, tris, p["id"])
        listing.append({"file": fn, "name": p["id"], "parent": jid, "material": p.get("mat", "white"),
                        "hw": bool(p.get("hw")), "label": (p.get("label") or "")[:120]})
    if missing:
        raise SystemExit(f"Page groups not mapped in parts_from.groups: {', '.join(sorted(missing))}")
    json.dump({"source": os.path.basename(viewer), "frame": "rig frame, zero pose, mm", "parts": listing},
              open(os.path.join(a.out, "parts.json"), "w"), indent=1)
    n_hw = sum(1 for x in listing if x["hw"])
    print(f"wrote {len(listing)} parts ({len(listing) - n_hw} printed, {n_hw} hardware) to {a.out}")


if __name__ == "__main__":
    main()
