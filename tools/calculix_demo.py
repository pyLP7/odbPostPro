"""Make the figures of the guide without Abaqus.

The example plate is solved with the open-source solver CalculiX (``ccx``). Its
results are fed to odbPostPro through the stand-in used by the tests, and PyVista
draws the images. They show what a run delivers, not how Abaqus/Viewer looks.

    pip install numpy pyvista && python tools/calculix_demo.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

import numpy as np
import pyvista as pv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests"), os.path.join(ROOT, "examples")]

import fake_abaqus as fake  # noqa: E402
import make_plate  # noqa: E402

from odbpostpro import config, runner  # noqa: E402

STEPS = ("Tension", "Tension_and_bending")
STRESS = ("S11", "S22", "S33", "S12", "S13", "S23")
VIEWS = {"Front": ((0, 0, 1), (0, 1, 0))}


def read_dat(path):
    """Integration-point stresses, one array [element, point, 6 stresses] per step."""
    steps = []
    with open(path) as handle:
        for line in handle:
            if line.strip().startswith("stresses"):
                steps.append([])
            parts = line.split()
            if len(parts) == 8 and steps and parts[0].isdigit():
                steps[-1].append([float(p) for p in parts])
    return [np.array(rows) for rows in steps]


def read_frd(path):
    """Nodal results as [{'DISP': {node: values}, 'STRESS': {...}}, ...]."""
    steps, name = [], None
    with open(path) as handle:
        for line in handle:
            code = line[:3]
            if code == " -4":
                name = line.split()[1]
                if name == "DISP":
                    steps.append({})
                steps[-1][name] = {}
            elif code == " -1" and name:
                values = line[13:].rstrip("\n")
                steps[-1][name][int(line[3:13])] = [
                    float(values[i:i + 12]) for i in range(0, len(values), 12)]
            elif code == " -3":
                name = None
    return steps


def build_odb(nodes, elements, ring, dat, frd):
    items = {n: fake.element(n, c, "PLATE-1") for n, c in elements.items()}
    outer = [e for n, e in items.items() if n not in set(ring)]
    sets = [("HOLE_RING", fake.Item(elements=[items[n] for n in ring])),
            ("OUTER_PLATE", fake.Item(elements=outer))]
    instance = fake.Item(name="PLATE-1", elementSets=fake.Repository(sets), sectionAssignments=[
        fake.Item(sectionName="Section-" + name, region=region) for name, region in sets])
    labels = np.array(sorted(nodes))
    steps = []
    for name, rows, nodal in zip(STEPS, dat, frd):
        # ccx writes xx yy zz xy xz yz, the same order as Abaqus.
        stress = fake.Field("INTEGRATION_POINT", STRESS, [fake.Block(
            instance, rows[:, 2:], elements=rows[:, 0].astype(int), points=rows[:, 1].astype(int))])
        moves = fake.Field("NODAL", ("U1", "U2", "U3"), [fake.Block(
            instance, [nodal["DISP"][n][:3] for n in labels], nodes=labels)])
        steps.append((name, fake.Item(frames=[fake.Item(
            frameValue=1.0, fieldOutputs=fake.Repository([("S", stress), ("U", moves)]))])))
    return fake.Odb([instance], [], steps)


class Renderer(object):
    """Draws what the recorded viewer state describes."""

    def __init__(self, nodes, elements, frd, size):
        self.labels = sorted(nodes)
        index = {n: i for i, n in enumerate(self.labels)}
        self.numbers = np.array(sorted(elements))
        cells = np.array([[8] + [index[n] for n in elements[e]] for e in self.numbers]).ravel()
        self.mesh = pv.UnstructuredGrid(
            cells, np.full(len(elements), pv.CellType.HEXAHEDRON),
            np.array([nodes[n] for n in self.labels]))
        self.ring, self.frd, self.size = None, frd, size

    def __call__(self, path, viewport):
        display = viewport.odbDisplay
        state = display.state
        result = self.frd[state["step"]]
        moves = np.array([result["DISP"][n][:3] for n in self.labels])
        mesh = self.mesh.copy()
        if state["variableLabel"] == "U":
            mesh["value"], title = fake.invariant("MAGNITUDE", moves), "U, Magnitude (mm)"
        else:
            # The frd file orders the shear terms xy yz zx.
            raw = np.array([result["STRESS"][n] for n in self.labels])[:, [0, 1, 2, 3, 5, 4]]
            mesh["value"], title = fake.invariant("MISES", raw), "S, Mises (MPa)"
        leaf = display.displayGroup.state["leaf"]
        if leaf.kind == "LeafFromElementSets":
            mesh = mesh.extract_cells(np.isin(self.numbers, self.ring))
            moves = moves[mesh["vtkOriginalPointIds"]]
        # Like the automatic scale in Abaqus: 10% of the model size.
        scale = 0.1 * self.mesh.length / np.linalg.norm(moves, axis=1).max()
        mesh.points = mesh.points + min(scale, 100) * moves
        outline = None
        limits = [mesh["value"].min(), mesh["value"].max()]
        contour = display.contourOptions.state
        if repr(contour["minAutoCompute"]) == "OFF":
            limits[0] = contour["minValue"]
        if repr(contour["maxAutoCompute"]) == "OFF":
            limits[1] = contour["maxValue"]
        if repr(state["viewCut"]) == "ON":
            cut = display.viewCuts[state["viewCutNames"][0]].state
            outline = mesh.extract_surface(algorithm="dataset_surface").extract_feature_edges(30)
            if repr(cut["shape"]) == "PLANE":
                mesh = mesh.clip(normal=cut["normal"], origin=(0, cut["position"], 0))
            else:
                mesh = mesh.clip_scalar(scalars="value", value=cut["value"], invert=False)

        plotter = pv.Plotter(off_screen=True, window_size=self.size)
        plotter.set_background("white")
        plotter.enable_anti_aliasing("ssaa")
        if mesh.n_cells:
            plotter.add_mesh(mesh, scalars="value", cmap="turbo", n_colors=12, clim=limits,
                             show_edges=True, edge_color="#333333", line_width=0.5,
                             scalar_bar_args={"title": title, "color": "black", "n_labels": 7,
                                              "vertical": True, "position_x": 0.07,
                                              "position_y": 0.3, "height": 0.6, "width": 0.06,
                                              "title_font_size": 22, "label_font_size": 20,
                                              "fmt": "%.3g"})
        if outline is not None:
            plotter.add_mesh(outline, color="#888888", line_width=1)
        plotter.add_axes(color="black")
        camera = viewport.view.state
        if camera["last_args"]:
            direction, up = VIEWS[camera["last_args"][0].name]
        else:
            direction, up = camera["cameraPosition"], camera["cameraUpVector"]
        plotter.view_vector(direction, viewup=up)
        plotter.camera.zoom(1.15)
        plotter.screenshot(path)
        plotter.close()


def main():
    figures = os.path.join(ROOT, "docs", "figures")
    output = os.path.join(ROOT, "docs", "sample_report")
    work = tempfile.mkdtemp()
    try:
        nodes, elements, ring = make_plate.write_inp(os.path.join(work, "plate.inp"), flat=True)
        subprocess.check_call(["ccx", "plate"], cwd=work, stdout=subprocess.DEVNULL)
        dat = read_dat(os.path.join(work, "plate.dat"))
        frd = read_frd(os.path.join(work, "plate.frd"))
        with open(os.path.join(ROOT, "examples", "plate_with_hole.json")) as handle:
            settings = json.load(handle)
        settings.update(odb=os.path.join(work, "plate_with_hole.odb"), output_dir=output,
                        image_size=[1200, 750],
                        title="Plate with a central hole (CalculiX demo, not Abaqus output)")
        open(settings["odb"], "w").close()
        shutil.rmtree(output, ignore_errors=True)
        renderer = Renderer(nodes, elements, frd, settings["image_size"])
        renderer.ring = ring
        fake.install(build_odb(nodes, elements, ring, dat, frd), renderer=renderer)
        runner.run(config.normalise(settings))
    finally:
        shutil.rmtree(work)
    images = os.path.join(output, "images")
    os.makedirs(figures, exist_ok=True)
    for target, source in {
            "displacement": "Tension/frame_0000/all__Displacement__Front",
            "mises_front": "Tension/frame_0000/all__Mises__Front",
            "mises_ring": "Tension/frame_0000/Hole_ring__Mises__Oblique",
            "mises_cut": "Tension_and_bending/frame_0000/all__Mises_section__Oblique",
            "mises_iso": "Tension_and_bending/frame_0000/all__Mises_above_200__Oblique",
            "mises_bending": "Tension_and_bending/frame_0000/all__Mises__Oblique"}.items():
        shutil.copy(os.path.join(images, *source.split("/")) + ".png",
                    os.path.join(figures, target + ".png"))


if __name__ == "__main__":
    main()
