"""Small stand-in for the parts of Abaqus that odbPostPro uses.

It records every viewer call in ``CALLS``, so the tests can compare them with
the published signatures. It does not prove that Abaqus draws what we expect.
"""
from __future__ import absolute_import

import sys
import types

import numpy as np

CALLS = []
MODULES = ("abaqus", "abaqusConstants", "visualization", "displayGroupOdbToolset", "odbAccess")
CONSTANTS = """ALL_ELEMENTS AUTO ABSOLUTE CENTROID COMPONENT CONTOURS_ON_DEF DEFAULT_MODEL
ELEMENT_CENTROID ELEMENT_FACE ELEMENT_NODAL INTEGRATION_POINT INV3 INVARIANT ISOSURFACE MAGNITUDE
MAX_PRINCIPAL MID_PRINCIPAL MIN_PRINCIPAL MISES NODAL OFF ON PLANE PNG PRESS TRESCA UNIFORM
WHOLE_ELEMENT""".split()


class Constant(object):
    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return self.name


class Item(object):
    """Attribute container."""

    def __init__(self, **attributes):
        self.__dict__.update(attributes)


class Repository(dict):
    """Keeps insertion order also in Python 2."""

    def __init__(self, items=()):
        dict.__init__(self)
        self._order = []
        for key, value in items:
            self[key] = value

    def __setitem__(self, key, value):
        if key not in self:
            self._order.append(key)
        dict.__setitem__(self, key, value)

    def keys(self):
        return list(self._order)

    def values(self):
        return [self[key] for key in self._order]


def invariant(name, data):
    if name == "MAGNITUDE":
        return np.sqrt((data ** 2).sum(axis=1))
    s11, s22, s33, s12, s13, s23 = data.T
    if name == "MISES":
        return np.sqrt(0.5 * ((s11 - s22) ** 2 + (s22 - s33) ** 2 + (s33 - s11) ** 2)
                       + 3 * (s12 ** 2 + s13 ** 2 + s23 ** 2))
    tensor = np.array([[s11, s12, s13], [s12, s22, s23], [s13, s23, s33]]).transpose(2, 0, 1)
    values = np.linalg.eigvalsh(tensor)
    return values[:, {"MIN_PRINCIPAL": 0, "MID_PRINCIPAL": 1, "MAX_PRINCIPAL": 2}[name]]


class Block(object):
    def __init__(self, instance, data, elements=None, nodes=None, points=None, double=False):
        self.instance, self._data, self.double = instance, np.asarray(data, dtype=float), double
        self.elementLabels, self.nodeLabels, self.integrationPoints = elements, nodes, points

    @property
    def data(self):
        if self.double:
            raise RuntimeError("Underlying data is in double precision")
        return self._data


class Field(object):
    def __init__(self, position, components, blocks):
        self.locations = [Item(position=Constant(position))]
        self.componentLabels = tuple(components)
        self.bulkDataBlocks = blocks

    def getScalarField(self, invariant=None, componentLabel=None):
        blocks = []
        for b in self.bulkDataBlocks:
            if invariant is not None:
                data = globals()["invariant"](invariant.name, b._data)
            else:
                data = b._data[:, self.componentLabels.index(componentLabel)]
            blocks.append(Block(b.instance, data.reshape(-1, 1), b.elementLabels, b.nodeLabels,
                                b.integrationPoints, b.double))
        return Field(self.locations[0].position.name, (), blocks)

    @property
    def values(self):
        for b in self.bulkDataBlocks:
            for i, number in enumerate(b._data.reshape(-1)):
                value = Item(instance=b.instance, dataDouble=float(number),
                             elementLabel=None if b.elementLabels is None else b.elementLabels[i],
                             nodeLabel=None if b.nodeLabels is None else b.nodeLabels[i],
                             integrationPoint=(None if b.integrationPoints is None
                                               else b.integrationPoints[i]))
                if not b.double:
                    value.data = value.dataDouble
                yield value


class Odb(object):
    def __init__(self, instances, assembly_sets, steps):
        self.rootAssembly = Item(instances=Repository((i.name, i) for i in instances),
                                 elementSets=Repository(assembly_sets))
        self.steps = Repository(steps)
        self.closed = False

    def close(self):
        self.closed = True


class Recorder(object):
    """Accepts any call, records it and keeps the values that were set."""

    def __init__(self, kind, **attributes):
        self._kind, self.state = kind, {}
        self.__dict__.update(attributes)

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)

        def call(*args, **kwargs):
            CALLS.append((self._kind, name, args, kwargs))
            self.state.update(kwargs)
            if args or kwargs:  # fitView() has neither and changes nothing here
                self.state["last_args"] = args
        return call


class Display(Recorder):
    def __init__(self):
        Recorder.__init__(self, "OdbDisplay", viewCuts=Repository(),
                          display=Recorder("DisplayOptions"),
                          commonOptions=Recorder("CommonOptions"),
                          contourOptions=Recorder("ContourOptions"),
                          displayGroup=Recorder("DisplayGroup"))

    def ViewCut(self, **kwargs):
        CALLS.append(("OdbDisplay", "ViewCut", (), kwargs))
        self.viewCuts[kwargs["name"]] = Recorder("ViewCut")
        self.viewCuts[kwargs["name"]].state.update(kwargs)


class Session(Recorder):
    def __init__(self, odb, needs_upgrade, renderer):
        views = Repository((n, Item(name=n)) for n in
                           ("Front", "Back", "Top", "Bottom", "Left", "Right", "Iso"))
        Recorder.__init__(self, "Session", views=views, printOptions=Recorder("PrintOptions"),
                          pngOptions=Recorder("PngOptions"))
        self._odb, self._needs_upgrade, self._renderer = odb, needs_upgrade, renderer

    def openOdb(self, **kwargs):
        CALLS.append(("Session", "openOdb", (), kwargs))
        return self._odb

    def isUpgradeRequiredForOdb(self, upgradeRequiredOdbPath):
        return self._needs_upgrade

    def Viewport(self, **kwargs):
        CALLS.append(("Session", "Viewport", (), kwargs))
        return Recorder("Viewport", odbDisplay=Display(), view=Recorder("View"),
                        viewportAnnotationOptions=Recorder("ViewportAnnotationOptions"))

    def printToFile(self, **kwargs):
        CALLS.append(("Session", "printToFile", (), kwargs))
        path = kwargs["fileName"] + ".png"
        if self._renderer:
            self._renderer(path, kwargs["canvasObjects"][0])
        else:
            with open(path, "wb") as handle:
                handle.write(b"fake image")


def install(odb, needs_upgrade=False, renderer=None):
    """Make ``import abaqus`` and friends return the stand-ins."""
    remove()
    session = Session(odb, needs_upgrade, renderer)
    modules = dict((name, types.ModuleType(name)) for name in MODULES)
    for name in CONSTANTS:
        setattr(modules["abaqusConstants"], name, Constant(name))
    modules["abaqus"].session = session
    modules["odbAccess"].openOdb = lambda path, readOnly: odb
    modules["odbAccess"].isUpgradeRequiredForOdb = session.isUpgradeRequiredForOdb

    def leaf(kind):
        def create(**kwargs):
            CALLS.append((kind, "__init__", (), kwargs))
            return Item(kind=kind, **kwargs)
        return create
    for kind in ("Leaf", "LeafFromPartInstance", "LeafFromElementSets",
                 "LeafFromModelElemLabels"):
        setattr(modules["displayGroupOdbToolset"], kind, leaf(kind))
    sys.modules.update(modules)
    return session


def remove():
    """Forget the stand-ins and the modules that imported them."""
    del CALLS[:]
    for name in MODULES + ("odbpostpro.viewer",):
        sys.modules.pop(name, None)
    package = sys.modules.get("odbpostpro")
    if package is not None and hasattr(package, "viewer"):
        del package.viewer


def element(label, connectivity, instance):
    return Item(label=label, connectivity=tuple(connectivity), instanceName=instance)


def small_odb(double=False):
    """Two instances, two sections, three steps (one of them without frames)."""
    a = [element(1, (1, 2), "A-1"), element(2, (2, 3), "A-1"), element(3, (3, 4), "A-1")]
    b = [element(1, (1, 2), "B.1-1")]
    first = Item(name="A-1", elementSets=Repository([("ENDS", Item(elements=[a[0], a[2]]))]),
                 sectionAssignments=[
                     Item(sectionName="Skin", region=Item(elements=a[:2])),
                     Item(sectionName="Core", region=Item(elements=a[2:]))])
    second = Item(name="B.1-1", elementSets=Repository([("ALL", Item(elements=b))]),
                  sectionAssignments=[Item(sectionName="Skin", region=Item(elements=b))])

    def frame(time, factor):
        stress = np.zeros((6, 6))
        stress[:, 0] = np.array([10, 20, 30, 40, -50, 5]) * factor
        fields = [
            ("S", Field("INTEGRATION_POINT", ("S11", "S22", "S33", "S12", "S13", "S23"), [
                Block(first, stress, elements=[1, 1, 2, 2, 3, 3], points=[1, 2] * 3,
                      double=double),
                Block(second, stress[:1] * 100, elements=[1], points=[1], double=double)])),
            ("U", Field("NODAL", ("U1", "U2", "U3"), [
                Block(first, np.outer([1, 2, 3, 4], [3, 4, 0]) * factor, nodes=[1, 2, 3, 4],
                      double=double),
                Block(second, np.outer([10, 20], [3, 4, 0]) * factor, nodes=[1, 2],
                      double=double)])),
            ("PEEQ", Field("INTEGRATION_POINT", (), [
                Block(first, [[0.0], [0.1]], elements=[1, 3], points=[1, 1], double=double)]))]
        return Item(frameValue=time, fieldOutputs=Repository(fields))

    steps = [("Preload 3.5 kN", Item(frames=[frame(0.0, 0), frame(1.0, 1)])),
             ("Empty", Item(frames=[])),
             ("Service", Item(frames=[frame(0.0, 1), frame(0.5, 2), frame(1.0, 3)]))]
    return Odb([first, second], [("MIXED", Item(elements=[[a[1]], b]))], steps)
