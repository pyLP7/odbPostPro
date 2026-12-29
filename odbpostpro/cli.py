"""Command line shared by Abaqus/CAE, Abaqus/Viewer, ``abaqus python`` and plain Python."""
from __future__ import absolute_import

import argparse
import traceback

from . import __version__, config, model, report, runner


def script_arguments(argv):
    """Abaqus keeps its own options in sys.argv; ours come after '--'."""
    return argv[argv.index("--") + 1:] if "--" in argv else argv[1:]


def build_parser():
    parser = argparse.ArgumentParser(
        prog="run_odbpostpro.py", description="Post-process an Abaqus odb from a JSON file.")
    parser.add_argument("config", help="JSON configuration file, or an .odb to use the defaults")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--list", action="store_true",
                       help="list steps, instances, sets, sections and fields, then stop")
    group.add_argument("--no-images", action="store_true",
                       help="numbers only; works with 'abaqus python'")
    group.add_argument("--report-only", action="store_true",
                       help="rebuild the CSV and HTML from results.json; needs no Abaqus")
    parser.add_argument("--version", action="version", version=__version__)
    return parser


def main(argv):
    """Return the process exit code."""
    options = build_parser().parse_args(script_arguments(argv))
    try:
        if options.config.lower().endswith(".odb"):
            cfg = config.normalise({"odb": options.config})
        else:
            cfg = config.load(options.config)
        if options.report_only:
            data = report.read_json(cfg["output_dir"])
            report.write_csv(data, cfg["output_dir"])
            runner.log("Report written to " + report.write_html(data, cfg["output_dir"]))
        elif options.list:
            odb = runner.open_odb(cfg["odb"], with_images=False)
            try:
                runner.log(model.describe(odb))
            finally:
                odb.close()
        else:
            runner.run(cfg, with_images=not options.no_images)
    except (config.ConfigError, model.SelectionError, IOError) as error:
        runner.log("Error: %s" % error)
        return 2
    except Exception:
        # Abaqus hides tracebacks in noGUI mode, so print them here.
        runner.log(traceback.format_exc())
        return 1
    return 0
