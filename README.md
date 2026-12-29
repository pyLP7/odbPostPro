<div align="center">

# odbPostPro

**From an Abaqus `.odb` to images, numbers and a report, with one JSON file.**

[![tests](https://github.com/pyLP7/odbPostPro/actions/workflows/tests.yml/badge.svg)](https://github.com/pyLP7/odbPostPro/actions/workflows/tests.yml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
![Abaqus 2022+](https://img.shields.io/badge/Abaqus-2022%2B-0b5cad.svg)
![Python 2.7 and 3](https://img.shields.io/badge/python-2.7%20%7C%203-3776ab.svg)

[Quick start](#quick-start) · [Example odb files](#where-to-find-an-odb) · [Configuration](#configuration) · [Guide (PDF)](docs/guide.pdf)

</div>

Every design iteration means a new `.odb` and the same clicks: set the view, isolate the part, fix
the contour limits, save the picture. odbPostPro keeps those choices in a file, so the next
iteration gets the same views, the same limits and the same file names.

| Cut at Y = 0 | One element set |
|:---:|:---:|
| ![Mises stress on a plate cut along its centre line](docs/figures/mises_cut.png) | ![Mises stress in the elements around the hole](docs/figures/mises_ring.png) |
| **Material above 200 MPa** | **Displacement** |
| ![Only the material above 200 MPa, at the edge of the hole](docs/figures/mises_iso.png) | ![Displacement magnitude of the plate](docs/figures/displacement.png) |

*Demo figures: solved with CalculiX and drawn with PyVista. They are not Abaqus/Viewer screenshots.*

> [!IMPORTANT]
> **Version 0.1 has not yet been confirmed on a real Abaqus installation.** The tests run against a
> stand-in for the Abaqus API, and the viewer calls are checked against published signatures.
> If you try it, please [open an issue](https://github.com/pyLP7/odbPostPro/issues) with your
> Abaqus version and the result.

## How it works

```mermaid
flowchart LR
    A[config.json] --> C[odbPostPro]
    B[(model.odb)] --> C
    C --> D[Contour images]
    C --> E[Min and max values]
    D --> F[report.html]
    E --> F
    E --> G[summary.csv]
```

## What it does

- Loops over steps, frames, regions, plots and views without opening the GUI
- Isolates part instances, element sets or sections
- Plots any field output: invariants, components or scalars, with fixed or automatic limits
- Cuts the model with a plane, or shows only the material above a threshold
- Finds the minimum and maximum with element, node and integration point
- Writes `report.html`, `summary.csv` and `results.json`

It needs no packages beyond those that come with Abaqus. The target is Abaqus 2022 or later;
the code runs on both Python 2.7 (up to Abaqus 2023) and Python 3 (from Abaqus 2024).

## Quick start

```
git clone https://github.com/pyLP7/odbPostPro.git
cd odbPostPro/examples
python make_plate.py
abaqus job=plate_with_hole interactive
abaqus viewer noGUI=../run_odbpostpro.py -- plate_with_hole.json
```

Open `examples/results_plate/report.html`. The `--` separates the options of Abaqus from those
of the tool.

<details>
<summary>What the report looks like</summary>

![Top of the HTML report, with the table of extreme values and the images](docs/figures/report.png)

</details>

### Your own model

List the available names first, then copy and edit
`examples/plate_with_hole.json`:

```
abaqus python run_odbpostpro.py model.odb --list
```

| Command | Result |
|---|---|
| `abaqus viewer noGUI=run_odbpostpro.py -- config.json` | Images, numbers and report |
| `abaqus python run_odbpostpro.py config.json --no-images` | Numbers and report, no viewer |
| `abaqus python run_odbpostpro.py model.odb --list` | Steps, instances, sets, sections, fields |
| `python run_odbpostpro.py config.json --report-only` | Report rebuilt from `results.json` |

`abaqus cae noGUI=...` works like `abaqus viewer noGUI=...`. You can also pass an `.odb` instead
of a JSON file to use the default settings.

## Where to find an .odb

| Source | How | Licence |
|---|---|---|
| Plate with a hole (this repository) | `python make_plate.py`, then solve it | MIT |
| Abaqus viewer tutorial | `abaqus fetch job=viewer_tutorial`, then use `viewer_tutorial.json` | Comes with Abaqus; do not redistribute |
| [ODBPlotter example files](https://data.mendeley.com/datasets/g9m574ybt8/2) | Download from Mendeley Data | MIT |

An `.odb` from an older release must be upgraded first:
`abaqus upgrade job=new_name odb=old_name`.

## Configuration

```json
{
  "odb": "model.odb",
  "views": ["Front", "Iso"],
  "regions": ["all", {"name": "Bracket", "type": "instance", "items": ["BRACKET-1"]}],
  "plots": [
    {"name": "Displacement", "variable": "U", "invariant": "magnitude"},
    {"name": "Mises", "variable": "S", "invariant": "mises", "min": 0, "max": 350}
  ]
}
```

Only `odb` is required. Relative paths start from the folder of the JSON file.

| Key | Values | Default |
|---|---|---|
| `odb` | Path of the output database | |
| `title` | Title of the report | Name of the odb |
| `output_dir` | Folder for the results | `"results"` |
| `steps` | `"all"` or a list of names | `"all"` |
| `frames` | `"last"`, `"all"` or a list of indices (`-1` is the last) | `"last"` |
| `views` | `Front`, `Back`, `Top`, `Bottom`, `Left`, `Right`, `Iso`, or a custom view | `["Iso"]` |
| `regions` | `"all"` or objects with `name`, `type` (`instance`, `set`, `section`) and `items` | `["all"]` |
| `plots` | See below | Displacement and Mises |
| `image_size` | `[width, height]` in pixels | `[1600, 1000]` |
| `deformation_scale` | `"auto"` or a number | `"auto"` |

A custom view gives the direction from the model towards the camera:
`{"name": "Oblique", "direction": [1, -1.4, 1.2], "up": [0, 0, 1], "zoom": 1.5}`.

Each plot has these keys:

| Key | Meaning |
|---|---|
| `name` | Used in the report and in the file names |
| `variable` | Field output, for example `S`, `U`, `PEEQ` |
| `invariant` | `mises`, `magnitude`, `max_principal`, `mid_principal`, `min_principal`, `tresca`, `pressure`, `third_invariant` |
| `component` | For example `S11` or `U2`, instead of `invariant` |
| `position` | Output position, if the default one is not right |
| `min`, `max` | Contour limits; automatic if left out |
| `cut` | `{"axis": "X", "position": 0.0}` |
| `isosurface` | Show only what is above this value |

## Read the numbers correctly

- The tables contain the values **stored in the odb**. For stresses these are normally the
  integration points. The contour plot extrapolates them to the nodes and averages them, so its
  legend can show a different maximum.
- A cut or an isosurface changes the image only. The numbers always cover the whole region.
- A peak at a singular point (a sharp corner, a point load) grows as the mesh gets finer.

## Development

```
pip install numpy ruff "abqpy==2025.*"
python -m unittest discover -s tests
ruff check .
```

| Path | Content |
|---|---|
| `run_odbpostpro.py` | Script to give to Abaqus |
| `odbpostpro/` | The tool; only `viewer.py` needs the viewer |
| `examples/` | Example model and configurations |
| `tests/` | Tests and the stand-in for Abaqus |
| `docs/` | Guide and figures |

`tools/calculix_demo.py` solves the example with the open-source solver CalculiX and remakes
the figures.

## Licence

[MIT](LICENSE). Abaqus is a trademark of Dassault Systèmes. This project is independent and not
affiliated with or endorsed by Dassault Systèmes.
