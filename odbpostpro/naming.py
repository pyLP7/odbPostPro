"""File names that are safe on Windows and Linux."""
from __future__ import absolute_import

import os
import re


def safe_name(text):
    """Keep letters, digits, '-', '_' and '+'; everything else becomes '_'."""
    # Dots go too: Abaqus would take what follows the last one for an extension.
    return re.sub(r"[^A-Za-z0-9+-]+", "_", str(text)).strip("_") or "unnamed"


def image_path(step, frame_index, region, plot, view):
    """Path of an image relative to the output folder, always with '/'."""
    return "/".join(["images", safe_name(step), "frame_%04d" % frame_index,
                     "%s__%s__%s.png" % (safe_name(region), safe_name(plot), safe_name(view))])


def ensure_dir(path):
    if not os.path.isdir(path):
        os.makedirs(path)
