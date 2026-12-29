"""Read-only queries on an open odb: steps, frames, regions and extreme values.

Nothing here needs a viewport, so it also runs with ``abaqus python``.
"""
from __future__ import absolute_import

import numpy as np

from .config import INVARIANTS


class SelectionError(ValueError):
    """The configuration asks for something the odb does not contain."""


def _lookup(repository, name):
    """Case-insensitive lookup: Abaqus often stores names in upper case."""
    for key in repository.keys():
        if key.lower() == name.lower():
            return key
    return None


def _missing(what, name, available):
    names = sorted(available)
    more = "" if len(names) <= 20 else " ... (%d in total)" % len(names)
    return SelectionError("%s '%s' not found. Available: %s%s"
                          % (what, name, ", ".join(names[:20]) or "none", more))


def select_frames(odb, steps, frames):
    """Return [(step name, step index, [frame index, ...])], leaving out empty steps."""
    names = list(odb.steps.keys())
    if steps == "all":
        chosen = names
    else:
        chosen = []
        for name in steps:
            key = _lookup(odb.steps, name)
            if key is None:
                raise _missing("Step", name, names)
            chosen.append(key)
    result = []
    for name in chosen:
        count = len(odb.steps[name].frames)
        if count == 0:
            continue
        if frames == "last":
            indices = [count - 1]
        elif frames == "all":
            indices = list(range(count))
        else:
            indices = []
            for index in frames:
                actual = index + count if index < 0 else index
                if not 0 <= actual < count:
                    raise SelectionError("Step '%s' has frames 0 to %d, not %d"
                                         % (name, count - 1, index))
                if actual not in indices:
                    indices.append(actual)
        result.append((name, names.index(name), indices))
    if not result:
        raise SelectionError("The selected steps contain no frames")
    return result


def section_names(odb):
    names = set()
    for instance in odb.rootAssembly.instances.values():
        for assignment in instance.sectionAssignments:
            names.add(assignment.sectionName)
    return sorted(names)


def element_set_names(odb):
    """Assembly sets as 'SET', instance sets as 'INSTANCE.SET'."""
    names = list(odb.rootAssembly.elementSets.keys())
    for key in odb.rootAssembly.instances.keys():
        for name in odb.rootAssembly.instances[key].elementSets.keys():
            names.append("%s.%s" % (key, name))
    return sorted(names)


def _flatten(elements):
    """Assembly sets nest their elements by instance; instance sets do not."""
    for item in elements:
        if hasattr(item, "label"):
            yield item
        else:
            for element in _flatten(item):
                yield element


class Region(object):
    """A named part of the model.

    ``labels`` is None for the whole model. Otherwise it maps each instance name
    to its element and node labels, or to None for the complete instance.
    """

    def __init__(self, name, kind, items, labels):
        self.name, self.kind, self.items, self.labels = name, kind, items, labels

    def mask(self, instance_name, labels, nodal):
        """Boolean mask of the labels in this region, or None to keep them all."""
        if self.labels is None:
            return None
        if instance_name not in self.labels:
            return np.zeros(len(labels), dtype=bool)
        chosen = self.labels[instance_name]
        if chosen is None:
            return None
        return np.isin(labels, chosen["nodes" if nodal else "elements"])


def _collect(elements_by_instance):
    result = {}
    for name, elements in elements_by_instance.items():
        nodes = set()
        for element in elements:
            nodes.update(element.connectivity)
        result[name] = {"elements": np.array(sorted(set(e.label for e in elements)), dtype=int),
                        "nodes": np.array(sorted(nodes), dtype=int)}
    return result


def _set_elements(odb, name):
    assembly = odb.rootAssembly
    key = _lookup(assembly.elementSets, name)
    if key is not None:
        return key, list(_flatten(assembly.elementSets[key].elements)), None
    # Both instance and set names may contain dots, so compare the full name.
    for instance_name in assembly.instances.keys():
        sets = assembly.instances[instance_name].elementSets
        for set_name in sets.keys():
            full = "%s.%s" % (instance_name, set_name)
            if full.lower() == name.lower():
                return full, list(_flatten(sets[set_name].elements)), instance_name
    raise _missing("Element set", name, element_set_names(odb))


def resolve_region(odb, spec):
    """Turn a region from the configuration into a Region with real odb names."""
    assembly = odb.rootAssembly
    if spec["type"] == "all":
        return Region(spec["name"], "all", [], None)

    if spec["type"] == "instance":
        keys = []
        for name in spec["items"]:
            key = _lookup(assembly.instances, name)
            if key is None:
                raise _missing("Instance", name, assembly.instances.keys())
            keys.append(key)
        return Region(spec["name"], "instance", keys, dict((key, None) for key in keys))

    grouped, keys = {}, []
    if spec["type"] == "set":
        for name in spec["items"]:
            key, elements, owner = _set_elements(odb, name)
            keys.append(key)
            for element in elements:
                instance_name = owner or element.instanceName
                grouped.setdefault(instance_name, []).append(element)
    else:
        available = section_names(odb)
        lower = dict((name.lower(), name) for name in available)
        for name in spec["items"]:
            if name.lower() not in lower:
                raise _missing("Section", name, available)
            keys.append(lower[name.lower()])
        for instance_name in assembly.instances.keys():
            for assignment in assembly.instances[instance_name].sectionAssignments:
                if assignment.sectionName in keys:
                    grouped.setdefault(instance_name, []).extend(
                        _flatten(assignment.region.elements))
    if not grouped:
        raise SelectionError("Region '%s' contains no elements" % spec["name"])
    return Region(spec["name"], spec["type"], keys, _collect(grouped))


def label_ranges(labels):
    """[1, 2, 3, 7] -> ('1:3', '7'), the form expected by display-group leaves."""
    ranges, start, previous = [], None, None
    for label in labels:
        label = int(label)
        if start is None:
            start = label
        elif label != previous + 1:
            ranges.append((start, previous))
            start = label
        previous = label
    if start is not None:
        ranges.append((start, previous))
    return tuple("%d" % a if a == b else "%d:%d" % (a, b) for a, b in ranges)


def find_field(frame, plot):
    """The field output for a plot, or None if this frame does not have it."""
    if plot["variable"] not in frame.fieldOutputs.keys():
        return None
    field = frame.fieldOutputs[plot["variable"]]
    if "component" in plot and plot["component"] not in field.componentLabels:
        raise SelectionError("%s has no component '%s'. Available: %s"
                             % (plot["variable"], plot["component"],
                                ", ".join(field.componentLabels) or "none"))
    if not ("component" in plot or "invariant" in plot) and len(field.componentLabels) > 1:
        raise SelectionError("%s has several components: plot '%s' needs an 'invariant' or a "
                             "'component'" % (plot["variable"], plot["name"]))
    return field


def field_position(field, plot):
    """Name of the output position, for example INTEGRATION_POINT."""
    return plot.get("position") or str(field.locations[0].position)


def _scalar(field, plot):
    if "component" in plot:
        return field.getScalarField(componentLabel=plot["component"])
    if "invariant" in plot:
        import abaqusConstants
        constant = getattr(abaqusConstants, INVARIANTS[plot["invariant"]][1])
        return field.getScalarField(invariant=constant)
    return field


def _has(labels):
    return labels is not None and len(labels) > 0


def _blocks(field):
    """Yield (instance name, element labels, node labels, points, values)."""
    for block in field.bulkDataBlocks:
        try:
            data = block.data
        except Exception:  # Abaqus raises for double-precision output
            data = None
        if data is None:
            for item in _slow_blocks(field):
                yield item
            return
        name = block.instance.name if block.instance is not None else ""
        yield (name, block.elementLabels, block.nodeLabels, block.integrationPoints,
               np.asarray(data, dtype=float).reshape(-1))


def _slow_blocks(field):
    """One value at a time: slow, but it also reads double precision."""
    for value in field.values:
        try:
            number = value.data
        except Exception:
            number = value.dataDouble
        element = getattr(value, "elementLabel", None)
        node = getattr(value, "nodeLabel", None)
        point = getattr(value, "integrationPoint", None)
        yield (value.instance.name if value.instance is not None else "",
               None if element is None else [element], None if node is None else [node],
               None if point is None else [point], np.array([float(number)]))


def extremes(field, plot, region):
    """Smallest and largest stored value in the region, with their location.

    These are the values in the odb. A contour plot of an element quantity shows
    values extrapolated to the nodes and averaged, so the two can differ.
    """
    best = {}
    for name, elements, nodes, points, values in _blocks(_scalar(field, plot)):
        nodal = not _has(elements)
        labels = np.asarray(nodes if nodal else elements)
        keep = np.isfinite(values)
        mask = region.mask(name, labels, nodal)
        if mask is not None:
            keep &= mask
        indices = np.flatnonzero(keep)
        if not len(indices):
            continue
        for key, pick in (("min", np.argmin), ("max", np.argmax)):
            index = indices[pick(values[indices])]
            value = float(values[index])
            if key in best and not (value < best[key]["value"] if key == "min"
                                    else value > best[key]["value"]):
                continue
            best[key] = {
                "value": value, "instance": name,
                "element": None if nodal else int(elements[index]),
                "node": int(nodes[index]) if _has(nodes) else None,
                "point": int(points[index]) if _has(points) else None,
            }
    return best or None


def describe(odb):
    """Readable list of the names that can be used in a configuration."""
    lines = ["Steps:"]
    fields = {}
    for name in odb.steps.keys():
        frames = odb.steps[name].frames
        lines.append("  %s (%d frames)" % (name, len(frames)))
        if len(frames):
            outputs = frames[-1].fieldOutputs
            for key in outputs.keys():
                fields[key] = list(outputs[key].componentLabels)
    lines.append("Instances:")
    lines += ["  " + name for name in odb.rootAssembly.instances.keys()]
    lines.append("Element sets:")
    lines += ["  " + name for name in element_set_names(odb)]
    lines.append("Sections:")
    lines += ["  " + name for name in section_names(odb)]
    lines.append("Field outputs (last frame of each step):")
    lines += ["  %s%s" % (key, " [%s]" % ", ".join(fields[key]) if fields[key] else "")
              for key in sorted(fields)]
    return "\n".join(lines)
