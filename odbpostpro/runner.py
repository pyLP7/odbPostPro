"""Run a configuration: images, numbers and report."""
from __future__ import absolute_import, print_function

import os
import sys

from . import __version__, model, report
from .config import ConfigError
from .naming import ensure_dir, image_path


def log(message):
    # In noGUI mode Abaqus redirects sys.stdout to its own message area.
    stream = sys.__stdout__ or sys.stdout
    stream.write(message + "\n")
    stream.flush()


def open_odb(path, with_images):
    if not os.path.isfile(path):
        raise ConfigError("odb not found: %s" % path)
    if with_images:
        import visualization  # noqa: F401  (adds openOdb to the session)
        from abaqus import session as api
        arguments = {"name": path}
    else:
        import odbAccess as api
        arguments = {"path": path}
    if api.isUpgradeRequiredForOdb(upgradeRequiredOdbPath=path):
        raise ConfigError("%s comes from an older Abaqus release. Upgrade a copy first:\n"
                          "  abaqus upgrade job=<new name> odb=<old name>" % path)
    return api.openOdb(readOnly=True, **arguments)


def _label(plot):
    detail = plot.get("invariant") or plot.get("component")
    text = "%s (%s)" % (plot["variable"], detail) if detail else plot["variable"]
    if "cut" in plot:
        text += ", cut %s = %g" % (plot["cut"]["axis"], plot["cut"]["position"])
    if "isosurface" in plot:
        text += ", above %g" % plot["isosurface"]
    return text


def run(cfg, with_images=True):
    """Process the odb and return the path of the HTML report."""
    odb = open_odb(cfg["odb"], with_images)
    try:
        frames = model.select_frames(odb, cfg["steps"], cfg["frames"])
        regions = [model.resolve_region(odb, spec) for spec in cfg["regions"]]
        viewer = None
        if with_images:
            from .viewer import Viewer
            viewer = Viewer(odb, cfg["image_size"], cfg["deformation_scale"])
        ensure_dir(cfg["output_dir"])

        records, warnings = [], []
        for step_name, step_index, indices in frames:
            for frame_index in indices:
                log("%s, frame %d" % (step_name, frame_index))
                records += _frame(odb, cfg, viewer, regions, step_name, step_index,
                                  frame_index, warnings)
    finally:
        odb.close()
    if not records:
        raise model.SelectionError("Nothing to report: %s" % "; ".join(warnings))

    data = {"title": cfg["title"], "odb": os.path.basename(cfg["odb"]),
            "version": __version__, "warnings": warnings, "records": records}
    report.write_csv(data, cfg["output_dir"])
    report.write_json(data, cfg["output_dir"])
    path = report.write_html(data, cfg["output_dir"])
    for warning in warnings:
        log("Warning: " + warning)
    log("%d results written to %s" % (len(records), path))
    return path


def _frame(odb, cfg, viewer, regions, step_name, step_index, frame_index, warnings):
    frame = odb.steps[step_name].frames[frame_index]
    fields = []
    for plot in cfg["plots"]:
        field = model.find_field(frame, plot)
        if field is None:
            warnings.append("%s, frame %d: no %s output, plot '%s' skipped"
                            % (step_name, frame_index, plot["variable"], plot["name"]))
        else:
            fields.append((plot, field))
    if viewer and fields:
        viewer.set_frame(step_index, frame_index)

    records, numbers = [], {}
    for region in regions:
        if viewer and fields:
            viewer.show_region(region)
        for plot, field in fields:
            # Plots that differ only in cut or limits share the same numbers.
            key = (region.name, plot["variable"], plot.get("invariant"), plot.get("component"))
            if key not in numbers:
                numbers[key] = model.extremes(field, plot, region)
            found = numbers[key]
            if found is None:
                warnings.append("%s, frame %d: no %s values in region '%s'"
                                % (step_name, frame_index, plot["variable"], region.name))
                continue
            images = []
            if viewer:
                viewer.show_plot(plot, field)
                for view in cfg["views"]:
                    relative = image_path(step_name, frame_index, region.name,
                                          plot["name"], view["name"])
                    viewer.set_view(view)
                    viewer.save(os.path.join(cfg["output_dir"], *relative.split("/")))
                    images.append({"view": view["name"], "file": relative})
            records.append({
                "step": step_name, "frame": frame_index, "time": float(frame.frameValue),
                "region": region.name, "plot": plot["name"], "quantity": _label(plot),
                "min": found["min"], "max": found["max"], "images": images})
    return records
