"""Write the input file of a plate with a central hole. Standard library only.

    python make_plate.py            -> plate_with_hole.inp (Abaqus)
    python make_plate.py --flat     -> same model without *Part, for CalculiX

Units: mm, N, MPa. Two static steps: tension along X, then added bending about Y.
"""
from __future__ import division, print_function

import argparse
import io
import math

LENGTH, WIDTH, THICKNESS, RADIUS = 200.0, 100.0, 10.0, 10.0
RING = 25.0          # half side of the square block around the hole
N_ARC, N_RADIAL, N_OUTER, N_THICK = 10, 10, 12, 4
STRESS = 100.0       # remote tension in step 1
BENDING = 50.0       # extra bending stress at the outer faces in step 2


def _spaced(start, end, count, growth=1.0):
    weights = [growth ** i for i in range(count)]
    total, points, position = sum(weights), [start], 0.0
    for weight in weights:
        position += weight
        points.append(start + (end - start) * position / total)
    return points


def build():
    """Return nodes {label: xyz}, elements {label: 8 nodes} and the ring elements."""
    nodes, index, elements, ring = {}, {}, {}, []

    def node(x, y, z):
        key = (round(x, 5), round(y, 5), round(z, 5))
        if key not in index:
            index[key] = len(index) + 1
            nodes[index[key]] = key
        return index[key]

    layers = _spaced(-THICKNESS / 2, THICKNESS / 2, N_THICK)

    def extrude(quads, in_ring):
        for quad in quads:
            area = sum(quad[i][0] * quad[(i + 1) % 4][1] - quad[(i + 1) % 4][0] * quad[i][1]
                       for i in range(4))
            corners = quad if area > 0 else quad[::-1]
            for low, high in zip(layers, layers[1:]):
                label = len(elements) + 1
                elements[label] = ([node(x, y, low) for x, y in corners]
                                   + [node(x, y, high) for x, y in corners])
                if in_ring:
                    ring.append(label)

    # Square block around the hole: from the circle to the square, on 4 sides.
    fractions = _spaced(0.0, 1.0, N_RADIAL, 1.2)
    grid = []
    for i in range(4 * N_ARC + 1):
        side, t = divmod(i, N_ARC)
        edge = -RING + 2 * RING * t / N_ARC
        square = [(RING, edge), (-edge, RING), (-RING, -edge), (edge, -RING)][side % 4]
        angle = -math.pi / 4 + i * math.pi / (2 * N_ARC)
        circle = (RADIUS * math.cos(angle), RADIUS * math.sin(angle))
        grid.append([(c0 + (s0 - c0) * f, c1 + (s1 - c1) * f)
                     for f in fractions
                     for (c0, c1), (s0, s1) in [(circle, square)]])
    extrude([(grid[i][j], grid[i][j + 1], grid[i + 1][j + 1], grid[i + 1][j])
             for i in range(4 * N_ARC) for j in range(N_RADIAL)], True)

    # The rest of the plate: a regular grid that leaves out the block.
    middle = _spaced(-RING, RING, N_ARC)
    right = _spaced(RING, LENGTH / 2, N_OUTER, 1.1)
    top = _spaced(RING, WIDTH / 2, N_OUTER // 2, 1.1)
    xs = [-x for x in right[::-1]] + middle[1:-1] + right
    ys = [-y for y in top[::-1]] + middle[1:-1] + top
    extrude([((x0, y0), (x1, y0), (x1, y1), (x0, y1))
             for x0, x1 in zip(xs, xs[1:]) for y0, y1 in zip(ys, ys[1:])
             if not (abs(x0 + x1) < 2 * RING and abs(y0 + y1) < 2 * RING)], False)
    return nodes, elements, ring


def end_loads(nodes, elements, traction):
    """Consistent nodal forces along X on the face x = LENGTH/2 (2x2 Gauss points)."""
    loads = {}
    gauss = 1 / math.sqrt(3)
    signs = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
    for connectivity in elements.values():
        face = [n for n in connectivity if abs(nodes[n][0] - LENGTH / 2) < 1e-6]
        if len(face) != 4:
            continue
        y0, y1 = min(nodes[n][1] for n in face), max(nodes[n][1] for n in face)
        z0, z1 = min(nodes[n][2] for n in face), max(nodes[n][2] for n in face)
        for gy, gz in signs:
            force = traction((z0 + z1) / 2 + gz * gauss * (z1 - z0) / 2) * (y1 - y0) * (z1 - z0) / 4
            for n in face:
                sy = 1 if nodes[n][1] > (y0 + y1) / 2 else -1
                sz = 1 if nodes[n][2] > (z0 + z1) / 2 else -1
                shape = (1 + sy * gy * gauss) * (1 + sz * gz * gauss) / 4
                loads[n] = loads.get(n, 0.0) + force * shape
    return loads


def _set_lines(labels):
    labels = sorted(labels)
    return [", ".join(map(str, labels[i:i + 12])) for i in range(0, len(labels), 12)]


def write_inp(path, flat=False):
    nodes, elements, ring = build()
    inside = set(ring)
    outer = [label for label in elements if label not in inside]
    fixed = [n for n, xyz in nodes.items() if abs(xyz[0] + LENGTH / 2) < 1e-6]
    corner = [n for n in fixed if abs(nodes[n][1] + WIDTH / 2) < 1e-6]
    pin = [n for n in corner if abs(nodes[n][2] + THICKNESS / 2) < 1e-6]
    edge = [n for n in fixed if abs(nodes[n][2] + THICKNESS / 2) < 1e-6]
    prefix = "" if flat else "PLATE-1."

    out = ["*Heading", "Plate with a central hole - odbPostPro example (mm, N, MPa)"]
    if not flat:
        out.append("*Part, name=PLATE")
    out.append("*Node, nset=NALL" if flat else "*Node")
    out += ["%d, %.6f, %.6f, %.6f" % ((n,) + nodes[n]) for n in sorted(nodes)]
    out.append("*Element, type=C3D8I, elset=EALL")
    out += [", ".join(map(str, [e] + elements[e])) for e in sorted(elements)]
    for name, labels in (("HOLE_RING", ring), ("OUTER_PLATE", outer)):
        out += ["*Elset, elset=" + name] + _set_lines(labels)
    for name, labels in (("END_X", fixed), ("PIN_Y", pin), ("EDGE_Z", edge)):
        out += ["*Nset, nset=" + name] + _set_lines(labels)
    if not flat:
        out += ["*Solid Section, elset=HOLE_RING, material=STEEL", ",",
                "*Solid Section, elset=OUTER_PLATE, material=STEEL", ",", "*End Part",
                "*Assembly, name=ASSEMBLY", "*Instance, name=PLATE-1, part=PLATE",
                "*End Instance", "*End Assembly"]
    out += ["*Material, name=STEEL", "*Elastic", "210000., 0.3"]
    if flat:
        out.append("*Solid Section, elset=EALL, material=STEEL")
    out += ["*Boundary", prefix + "END_X, 1, 1", prefix + "PIN_Y, 2, 2", prefix + "EDGE_Z, 3, 3"]

    steps = [("Tension", lambda z: STRESS),
             ("Tension_and_bending", lambda z: STRESS + BENDING * z / (THICKNESS / 2))]
    for name, traction in steps:
        out += ["*Step" if flat else "*Step, name=%s, nlgeom=NO" % name, "*Static",
                "*Cload, op=NEW"]
        out += ["%s%d, 1, %.8g" % (prefix, n, value)
                for n, value in sorted(end_loads(nodes, elements, traction).items())]
        if flat:
            out += ["*Node File", "U", "*El File", "S", "*El Print, elset=EALL", "S"]
        else:
            out += ["*Output, field", "*Node Output", "U, RF", "*Element Output", "S, E"]
        out.append("*End Step")
    with io.open(path, "w", encoding="ascii") as handle:
        handle.write(u"\n".join(out) + u"\n")
    return nodes, elements, ring


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--flat", action="store_true", help="write the CalculiX variant")
    parser.add_argument("-o", "--output", default="plate_with_hole.inp")
    options = parser.parse_args()
    n, e, _ = write_inp(options.output, options.flat)
    print("%s: %d nodes, %d elements" % (options.output, len(n), len(e)))
