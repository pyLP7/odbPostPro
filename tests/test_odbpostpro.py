"""Run with: python -m unittest discover -s tests"""
from __future__ import absolute_import, print_function

import csv
import inspect
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [ROOT, HERE, os.path.join(ROOT, "examples")]

import fake_abaqus  # noqa: E402
import make_plate  # noqa: E402

from odbpostpro import cli, config, model, naming, runner  # noqa: E402


def cfg(**changes):
    return config.normalise(dict({"odb": "x.odb"}, **changes))


class ConfigTest(unittest.TestCase):
    def test_defaults(self):
        c = cfg()
        self.assertEqual(c["title"], "x")
        self.assertEqual([p["name"] for p in c["plots"]], ["displacement", "mises"])
        self.assertEqual(c["regions"], [{"name": "all", "type": "all", "items": []}])

    def test_strings_are_native(self):
        c = config.normalise(json.loads(u'{"odb": "x.odb", "steps": ["A"]}'))
        self.assertIs(type(c["steps"][0]), str)

    def test_errors(self):
        bad = [
            {"odb": ""}, {"plot": []}, {"views": ["Side"]}, {"frames": ["last"]},
            {"frames": [True]},
            {"views": [{"name": "v"}]}, {"views": [{"name": "v", "direction": [0, 0, 0]}]},
            {"views": ["Iso", "Iso"]}, {"steps": []}, {"image_size": [10, 10]},
            {"deformation_scale": "big"}, {"regions": [{"name": "r", "type": "part"}]},
            {"regions": [{"name": "r", "type": "set", "items": []}]},
            {"plots": [{"name": "p", "variable": "S", "invariant": "von mises"}]},
            {"plots": [{"name": "p", "variable": "S", "min": 5, "max": 1}]},
            {"plots": [{"name": "a b", "variable": "S"}, {"name": "A_B", "variable": "U"}]},
            {"plots": [{"name": "p", "variable": "S", "cut": {"axis": "Q"}}]},
            {"plots": [{"name": "p", "variable": "S", "cut": {"axis": "X"}, "isosurface": 1}]},
        ]
        for changes in bad:
            with self.assertRaises(config.ConfigError, msg=str(changes)):
                cfg(**changes)

    def test_examples_are_valid(self):
        for name in ("plate_with_hole.json", "viewer_tutorial.json"):
            c = config.load(os.path.join(ROOT, "examples", name))
            self.assertTrue(c["odb"].startswith(os.path.join(ROOT, "examples")))

    def test_safe_names(self):
        self.assertEqual(naming.safe_name("Pressure 3.03 MPa; A/B"), "Pressure_3_03_MPa_A_B")
        self.assertEqual(naming.safe_name("..."), "unnamed")


class ModelTest(unittest.TestCase):
    def setUp(self):
        self.odb = fake_abaqus.small_odb()
        fake_abaqus.install(self.odb)
        self.addCleanup(fake_abaqus.remove)

    def value(self, region, plot, double=False, side="max"):
        odb = fake_abaqus.small_odb(double)
        spec = cfg(regions=[region], plots=[dict(plot, name="p")])
        frame = odb.steps["Service"].frames[0]
        found = model.resolve_region(odb, spec["regions"][0])
        field = model.find_field(frame, spec["plots"][0])
        result = model.extremes(field, spec["plots"][0], found)
        return result and result[side]

    def test_frames(self):
        self.assertEqual(model.select_frames(self.odb, "all", "last"),
                         [("Preload 3.5 kN", 0, [1]), ("Service", 2, [2])])
        self.assertEqual(model.select_frames(self.odb, ["service"], [-1, 0, 2]),
                         [("Service", 2, [2, 0])])
        with self.assertRaises(model.SelectionError):
            model.select_frames(self.odb, ["Service"], [3])
        with self.assertRaises(model.SelectionError):
            model.select_frames(self.odb, ["Empty"], "last")
        with self.assertRaises(model.SelectionError):
            model.select_frames(self.odb, ["Nope"], "last")

    def test_extremes_by_region(self):
        mises = {"variable": "S", "invariant": "mises"}
        cases = [
            ("all", 1000.0, "B.1-1", 1),
            ({"name": "r", "type": "instance", "items": ["a-1"]}, 50.0, "A-1", 3),
            ({"name": "r", "type": "set", "items": ["A-1.ends"]}, 50.0, "A-1", 3),
            ({"name": "r", "type": "set", "items": ["B.1-1.ALL"]}, 1000.0, "B.1-1", 1),
            ({"name": "r", "type": "set", "items": ["MIXED"]}, 1000.0, "B.1-1", 1),
            ({"name": "r", "type": "section", "items": ["core"]}, 50.0, "A-1", 3),
        ]
        for double in (False, True):
            for region, expected, instance, element in cases:
                found = self.value(region, mises, double)
                self.assertAlmostEqual(found["value"], expected)
                self.assertEqual((found["instance"], found["element"], found["node"]),
                                 (instance, element, None))

    def test_component_and_nodal(self):
        ends = {"name": "r", "type": "set", "items": ["A-1.ENDS"]}
        low = self.value(ends, {"variable": "S", "component": "S11"}, side="min")
        self.assertEqual((low["value"], low["element"], low["point"]), (-50.0, 3, 1))
        core = {"name": "r", "type": "section", "items": ["Core"]}
        low = self.value(core, {"variable": "U", "invariant": "magnitude"}, side="min")
        self.assertEqual((low["value"], low["node"], low["element"]), (15.0, 3, None))
        self.assertEqual(self.value("all", {"variable": "PEEQ"})["value"], 0.1)

    def test_no_values_in_region(self):
        other = {"name": "r", "type": "instance", "items": ["B.1-1"]}
        self.assertIsNone(self.value(other, {"variable": "PEEQ"}))

    def test_bad_names(self):
        for region in ({"name": "r", "type": "set", "items": ["ZZ"]},
                       {"name": "r", "type": "instance", "items": ["ZZ"]},
                       {"name": "r", "type": "section", "items": ["ZZ"]}):
            with self.assertRaises(model.SelectionError):
                self.value(region, {"variable": "S", "invariant": "mises"})
        for plot in ({"variable": "S", "component": "S99"}, {"variable": "S"}):
            with self.assertRaises(model.SelectionError):
                self.value("all", plot)

    def test_label_ranges(self):
        self.assertEqual(model.label_ranges([1, 2, 3, 7, 9, 10]), ("1:3", "7", "9:10"))
        self.assertEqual(model.label_ranges([]), ())

    def test_describe(self):
        text = model.describe(self.odb)
        for name in ("Service (3 frames)", "A-1.ENDS", "MIXED", "Core", "U [U1, U2, U3]"):
            self.assertIn(name, text)


class PipelineTest(unittest.TestCase):
    CONFIG = {
        "odb": "m.odb", "output_dir": "out", "title": "A <b> & c",
        "views": ["Front", {"name": "Skew", "direction": [1, 1, 1], "zoom": 2}],
        "regions": ["all", {"name": "one", "type": "instance", "items": ["A-1"]},
                    {"name": "ends", "type": "set", "items": ["A-1.ENDS"]},
                    {"name": "skin", "type": "section", "items": ["Skin"]}],
        "plots": [{"name": "u", "variable": "U", "component": "U1"},
                  {"name": "s", "variable": "S", "invariant": "mises", "max": 40},
                  {"name": "cut", "variable": "S", "invariant": "mises",
                   "cut": {"axis": "Y", "position": 2}},
                  {"name": "iso", "variable": "S", "invariant": "mises", "isosurface": 20},
                  {"name": "none", "variable": "CPRESS"}],
        "deformation_scale": 1,
    }

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder)
        self.addCleanup(fake_abaqus.remove)
        self.log, original = [], runner.log
        runner.log = self.log.append
        self.addCleanup(setattr, runner, "log", original)
        self.odb = fake_abaqus.small_odb()
        fake_abaqus.install(self.odb)
        self.path = self.write(self.CONFIG)
        open(os.path.join(self.folder, "m.odb"), "w").close()

    def write(self, data):
        path = os.path.join(self.folder, "c.json")
        with open(path, "w") as handle:
            json.dump(data, handle)
        return path

    def output(self, *parts):
        return os.path.join(self.folder, "out", *parts)

    def abaqus(self, *arguments):
        return cli.main(["ABQcaeK.exe", "-cae", "-noGUI", "run.py", "--", self.path]
                        + list(arguments))

    def test_full_run(self):
        self.assertEqual(self.abaqus(), 0, self.log)
        with open(self.output("summary.csv")) as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 2 * 4 * 4)  # frames, regions, plots with data
        with io.open(self.output("results.json"), encoding="utf-8") as handle:
            data = json.load(handle)
        images = [i["file"] for r in data["records"] for i in r["images"]]
        self.assertEqual(len(set(images)), 2 * 4 * 4 * 2)
        self.assertTrue(all(os.path.isfile(self.output(*i.split("/"))) for i in images))
        self.assertEqual(len(data["warnings"]), 2)
        with io.open(self.output("report.html"), encoding="utf-8") as handle:
            page = handle.read()
        self.assertIn("A &lt;b&gt; &amp; c", page)
        self.assertTrue(self.odb.closed)

    def test_state_does_not_leak_between_plots(self):
        self.assertEqual(self.abaqus(), 0, self.log)
        limits, cut, seen = None, None, []
        for kind, name, _, kwargs in fake_abaqus.CALLS:
            if kind == "ContourOptions":
                limits = repr(kwargs["maxAutoCompute"])
            elif kind == "OdbDisplay" and "viewCut" in kwargs:
                cut = repr(kwargs["viewCut"])
            elif name == "printToFile":
                seen.append((os.path.basename(kwargs["fileName"]).split("__")[1], limits, cut))
        self.assertEqual(set(seen), {("u", "ON", "OFF"), ("s", "OFF", "OFF"),
                                     ("cut", "ON", "ON"), ("iso", "ON", "ON")})

    def test_numbers_only_and_report_only(self):
        self.assertEqual(cli.main(["run.py", self.path, "--no-images"]), 0, self.log)
        self.assertFalse(os.path.exists(self.output("images")))
        self.assertFalse([c for c in fake_abaqus.CALLS if c[1] == "printToFile"])
        os.remove(self.output("report.html"))
        fake_abaqus.remove()
        self.assertEqual(cli.main(["run.py", self.path, "--report-only"]), 0, self.log)
        self.assertTrue(os.path.isfile(self.output("report.html")))

    def test_list(self):
        self.assertEqual(cli.main(["run.py", self.path, "--list"]), 0)
        self.assertIn("A-1.ENDS", self.log[0])
        self.assertEqual(cli.main(["run.py", os.path.join(self.folder, "m.odb"), "--list"]), 0)

    def test_clear_errors(self):
        fake_abaqus.install(self.odb, needs_upgrade=True)
        self.assertEqual(self.abaqus(), 2)
        self.assertIn("abaqus upgrade", self.log[-1])
        self.path = self.write(dict(self.CONFIG, odb="missing.odb"))
        self.assertEqual(self.abaqus(), 2)
        self.assertIn("missing.odb", self.log[-1])

    def test_calls_match_published_api(self):
        """Compare every recorded call with the Abaqus signatures in abqpy."""
        try:
            from abqpy.config import config as abqpy_config
        except ImportError:
            self.skipTest("abqpy is not installed")
        self.assertEqual(self.abaqus(), 0, self.log)
        calls = list(fake_abaqus.CALLS)
        fake_abaqus.remove()
        abqpy_config.skip_abaqus = True
        import abaqusConstants
        import displayGroupOdbToolset
        from abaqus import session
        from abaqus.Canvas.Viewport import Viewport
        from abaqus.OdbDisplay.CommonOptions import CommonOptions
        from abaqus.OdbDisplay.ContourOptions import ContourOptions
        from abaqus.OdbDisplay.OdbDisplay import OdbDisplay
        from abaqus.OdbDisplay.ViewCut import ViewCut
        from abaqus.UtilityAndView.View import View
        classes = {
            "Session": type(session), "Viewport": Viewport, "View": View,
            "OdbDisplay": OdbDisplay, "ViewCut": ViewCut, "CommonOptions": CommonOptions,
            "ContourOptions": ContourOptions, "PrintOptions": type(session.printOptions),
            "PngOptions": type(session.pngOptions),
        }
        checked = set()
        for kind, name, args, kwargs in calls:
            target = classes.get(kind) or getattr(displayGroupOdbToolset, kind, None)
            for value in kwargs.values():
                for item in value if isinstance(value, tuple) else (value,):
                    if isinstance(item, fake_abaqus.Constant):
                        self.assertTrue(hasattr(abaqusConstants, item.name), item.name)
            if target is None:
                continue
            allowed = inspect.signature(getattr(target, name)).parameters
            if "kwargs" not in allowed:
                self.assertFalse(set(kwargs) - set(allowed), (kind, name))
            checked.add((kind, name))
        self.assertGreater(len(checked), 15)


class ExampleTest(unittest.TestCase):
    def test_plate(self):
        nodes, elements, ring = make_plate.build()
        self.assertEqual(len(set(nodes.values())), len(nodes))
        self.assertTrue(0 < len(ring) < len(elements))
        volume = sum(make_plate_volume(nodes, c) for c in elements.values())
        solid = make_plate.THICKNESS * (make_plate.LENGTH * make_plate.WIDTH
                                        - 3.14159 * make_plate.RADIUS ** 2)
        self.assertAlmostEqual(volume / solid, 1, places=3)
        loads = make_plate.end_loads(nodes, elements, lambda z: make_plate.STRESS)
        self.assertAlmostEqual(sum(loads.values()), 100.0 * 100 * 10, places=6)


def make_plate_volume(nodes, connectivity):
    base = [nodes[n] for n in connectivity[:4]]
    area = 0.5 * sum(base[i][0] * base[(i + 1) % 4][1] - base[(i + 1) % 4][0] * base[i][1]
                     for i in range(4))
    return area * (nodes[connectivity[4]][2] - nodes[connectivity[0]][2])


if __name__ == "__main__":
    unittest.main()
