"""Contour images. This is the only module that needs Abaqus/CAE or Abaqus/Viewer."""
from __future__ import absolute_import

import os

import abaqusConstants as const
import displayGroupOdbToolset as dgo
import visualization  # noqa: F401  (adds odbDisplay to the viewports)
from abaqus import session

from .config import INVARIANTS
from .model import field_position, label_ranges
from .naming import ensure_dir

VIEWPORT = "odbPostPro"
PLANE_CUT = "odbPostPro-plane"
ISO_CUT = "odbPostPro-iso"
# Cut normal and a second axis lying in the cut plane
CUT_AXES = {"X": ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
            "Y": ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
            "Z": ((0.0, 0.0, 1.0), (1.0, 0.0, 0.0))}
# The viewer calls this position by another name than the odb API does.
VIEWER_POSITIONS = {"CENTROID": "ELEMENT_CENTROID"}


class Viewer(object):
    def __init__(self, odb, image_size, deformation_scale):
        width, height = image_size
        # Viewports are measured in mm: only the proportions matter here.
        self.viewport = session.Viewport(name=VIEWPORT, origin=(0.0, 0.0), width=200.0,
                                         height=200.0 * height / width)
        self.viewport.makeCurrent()
        self.viewport.setValues(displayedObject=odb)
        self.display = self.viewport.odbDisplay
        self.display.display.setValues(plotState=(const.CONTOURS_ON_DEF,))
        if deformation_scale == "auto":
            self.display.commonOptions.setValues(deformationScaling=const.AUTO)
        else:
            self.display.commonOptions.setValues(deformationScaling=const.UNIFORM,
                                                 uniformScaleFactor=float(deformation_scale))
        self.viewport.viewportAnnotationOptions.setValues(
            triad=const.ON, legend=const.ON, title=const.OFF, state=const.ON,
            compass=const.OFF)
        # Leaving out the background gives white pages.
        session.printOptions.setValues(vpBackground=const.OFF, vpDecorations=const.OFF,
                                       reduceColors=const.OFF)
        session.pngOptions.setValues(imageSize=(width, height))

    def set_frame(self, step_index, frame_index):
        self.display.setFrame(step=step_index, frame=frame_index)

    def show_region(self, region):
        if region.kind == "all":
            leaf = dgo.Leaf(leafType=const.DEFAULT_MODEL)
        elif region.kind == "instance":
            leaf = dgo.LeafFromPartInstance(partInstanceName=tuple(region.items))
        elif region.kind == "set":
            leaf = dgo.LeafFromElementSets(elementSets=tuple(region.items))
        else:
            # Labels avoid guessing how the viewer spells the section names.
            leaf = dgo.LeafFromModelElemLabels(elementLabels=tuple(
                (name, label_ranges(region.labels[name]["elements"]))
                for name in sorted(region.labels)))
        self.display.displayGroup.replace(leaf=leaf)

    def show_plot(self, plot, field):
        position = field_position(field, plot)
        arguments = {
            "variableLabel": plot["variable"],
            "outputPosition": getattr(const, VIEWER_POSITIONS.get(position, position)),
        }
        if "invariant" in plot:
            arguments["refinement"] = (const.INVARIANT, INVARIANTS[plot["invariant"]][0])
        elif "component" in plot:
            arguments["refinement"] = (const.COMPONENT, plot["component"])
        self.display.setPrimaryVariable(**arguments)

        # Always set both limits, or those of the previous plot would remain.
        limits = {}
        for key in ("min", "max"):
            if key in plot:
                limits[key + "AutoCompute"] = const.OFF
                limits[key + "Value"] = float(plot[key])
            else:
                limits[key + "AutoCompute"] = const.ON
        self.display.contourOptions.setValues(**limits)
        self._set_cut(plot)

    def _set_cut(self, plot):
        if "cut" in plot:
            normal, axis2 = CUT_AXES[plot["cut"]["axis"]]
            # One cut per axis, so that a new axis does not inherit the old position.
            name = "%s-%s" % (PLANE_CUT, plot["cut"]["axis"])
            if name not in self.display.viewCuts.keys():
                self.display.ViewCut(name=name, shape=const.PLANE, origin=(0.0, 0.0, 0.0),
                                     normal=normal, axis2=axis2)
            self.display.viewCuts[name].setValues(
                position=float(plot["cut"]["position"]), showModelAboveCut=const.OFF,
                showModelOnCut=const.ON, showModelBelowCut=const.ON)
        elif "isosurface" in plot:
            name = ISO_CUT
            if name not in self.display.viewCuts.keys():
                self.display.ViewCut(name=name, shape=const.ISOSURFACE)
            # The cut remembers the variable it was made with.
            self.display.viewCuts[name].updateVariable()
            self.display.viewCuts[name].setValues(
                value=float(plot["isosurface"]), showModelAboveCut=const.ON,
                showModelOnCut=const.ON, showModelBelowCut=const.OFF)
        else:
            self.display.setValues(viewCut=const.OFF)
            return
        self.display.setValues(viewCutNames=(name,), viewCut=const.ON)

    def set_view(self, view):
        camera = self.viewport.view
        if "direction" in view:
            # Position and target leave no doubt about which side we look from.
            camera.setValues(cameraPosition=tuple(float(v) for v in view["direction"]),
                             cameraTarget=(0.0, 0.0, 0.0),
                             cameraUpVector=tuple(float(v) for v in view["up"]))
        else:
            camera.setValues(session.views[view["name"]])
        camera.fitView()
        if "zoom" in view:
            camera.zoom(zoomFactor=float(view["zoom"]), mode=const.ABSOLUTE)

    def save(self, path):
        ensure_dir(os.path.dirname(path))
        # Abaqus adds the extension by itself.
        session.printToFile(fileName=os.path.splitext(path)[0], format=const.PNG,
                            canvasObjects=(self.viewport,))
        if not os.path.isfile(path):
            raise RuntimeError("Abaqus did not write %s" % path)
