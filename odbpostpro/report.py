"""Write the results as CSV, JSON and a self-contained HTML page (standard library only)."""
from __future__ import absolute_import

import csv
import io
import json
import os
import sys

RESULTS = "results.json"
COLUMNS = ["step", "frame", "time", "region", "plot", "quantity"]
LOCATION = ["value", "instance", "element", "node", "point"]

STYLE = """
body{font:15px/1.5 system-ui,sans-serif;color:#1c2430;margin:0 auto;max-width:1200px;padding:24px}
h1{margin-bottom:0}h2{margin-top:40px;border-bottom:1px solid #d5dae1;padding-bottom:4px}
.meta{color:#5b6675}.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%}
th,td{text-align:left;padding:6px 10px;border-bottom:1px solid #e4e8ed;vertical-align:top}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.where{display:block;color:#5b6675;font-size:12px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:16px;margin-top:16px}
figure{margin:0;border:1px solid #e4e8ed;border-radius:6px;overflow:hidden}
img{width:100%;display:block}figcaption{padding:8px 10px;font-size:13px}
.warn{background:#fff6dd;border-left:4px solid #e0a800;padding:8px 16px}
"""


def _open_csv(path):
    if sys.version_info[0] < 3:
        return open(path, "wb")
    return io.open(path, "w", newline="", encoding="utf-8")


def _write(path, text):
    if isinstance(text, bytes):
        text = text.decode("utf-8")
    with io.open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


def write_csv(data, folder):
    path = os.path.join(folder, "summary.csv")
    with _open_csv(path) as handle:
        writer = csv.writer(handle)
        writer.writerow(COLUMNS + ["%s_%s" % (side, name) for side in ("min", "max")
                                   for name in LOCATION])
        for record in data["records"]:
            row = [record[name] for name in COLUMNS]
            for side in ("min", "max"):
                row += ["" if record[side][name] is None else record[side][name]
                        for name in LOCATION]
            writer.writerow(row)
    return path


def write_json(data, folder):
    return _write(os.path.join(folder, RESULTS), json.dumps(data, indent=2, sort_keys=True))


def read_json(folder):
    with io.open(os.path.join(folder, RESULTS), encoding="utf-8") as handle:
        return json.load(handle)


def _esc(value):
    if isinstance(value, bytes):
        value = value.decode("utf-8")
    text = value if hasattr(value, "replace") else str(value)
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def _number(item):
    parts = [item["instance"]] if item["instance"] else []
    for key, label in (("element", "el."), ("node", "node"), ("point", "pt.")):
        if item[key] is not None:
            parts.append("%s %d" % (label, item[key]))
    return '<td class="n">%.4g<span class="where">%s</span></td>' % (
        item["value"], _esc(" ".join(parts)))


def write_html(data, folder):
    out = ['<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width,initial-scale=1">',
           "<title>%s</title><style>%s</style></head><body>" % (_esc(data["title"]), STYLE),
           "<h1>%s</h1>" % _esc(data["title"]),
           '<p class="meta">%s &middot; odbPostPro %s</p>' % (_esc(data["odb"]),
                                                              _esc(data["version"]))]
    if data["warnings"]:
        out.append('<div class="warn"><strong>Warnings</strong><ul>%s</ul></div>'
                   % "".join("<li>%s</li>" % _esc(w) for w in data["warnings"]))
    out.append('<p class="meta">The tables list the values stored in the odb. Contour plots of '
               "element quantities show values extrapolated to the nodes and averaged, so their "
               "legends can differ. View cuts and isosurfaces change the images only: the numbers "
               "always cover the whole region.</p>")
    groups = []
    for record in data["records"]:
        key = (record["step"], record["frame"], record["time"])
        if not groups or groups[-1][0] != key:
            groups.append((key, []))
        groups[-1][1].append(record)
    for (step, frame, time), records in groups:
        out.append("<h2>%s</h2><p class=\"meta\">Frame %d, step time %g</p>"
                   % (_esc(step), frame, time))
        out.append('<div class="scroll"><table><tr><th>Region</th><th>Plot</th><th>Quantity</th>'
                   '<th class="n">Min</th><th class="n">Max</th></tr>')
        for record in records:
            out.append("<tr><td>%s</td><td>%s</td><td>%s</td>%s%s</tr>" % (
                _esc(record["region"]), _esc(record["plot"]), _esc(record["quantity"]),
                _number(record["min"]), _number(record["max"])))
        out.append("</table></div>")
        figures = []
        for record in records:
            for image in record["images"]:
                caption = "%s, %s, %s view" % (_esc(record["region"]), _esc(record["quantity"]),
                                               _esc(image["view"]))
                figures.append('<figure><a href="%s"><img loading="lazy" src="%s" alt="%s"></a>'
                               "<figcaption>%s</figcaption></figure>"
                               % (_esc(image["file"]), _esc(image["file"]), caption, caption))
        if figures:
            out.append('<div class="grid">%s</div>' % "".join(figures))
    out.append("</body></html>")
    return _write(os.path.join(folder, "report.html"), "\n".join(out))
