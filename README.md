# odbPostPro

Turn an Abaqus `.odb` into contour images, a table of extreme values and an HTML report,
driven by one JSON file. Run it again on the next iteration and get the same views, the same
limits and the same file names.

![Mises stress around the hole, cut at Y = 0](docs/figures/mises_cut.png)

*Demo figure: solved with CalculiX and drawn with PyVista, not an Abaqus/Viewer screenshot.*

> **Status: 0.1, not yet confirmed on a real Abaqus installation.** The tests run against a
> stand-in for the Abaqus API, and the viewer calls are checked against published signatures.
> If you try it, please open an issue with your Abaqus version and the result.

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

For your own model, list the available names first, then copy and edit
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

`tools/calculix_demo.py` solves the example with the open-source solver CalculiX and remakes
the figures. The full guide is in [docs/guide.pdf](docs/guide.pdf).

## Licence

[MIT](LICENSE). Abaqus is a trademark of Dassault Systèmes. This project is independent and not
affiliated with or endorsed by Dassault Systèmes.
