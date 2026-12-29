"""Entry point.

    abaqus viewer noGUI=run_odbpostpro.py -- config.json      images and numbers
    abaqus python run_odbpostpro.py config.json --no-images   numbers only
    abaqus python run_odbpostpro.py model.odb --list          names in the odb
    python run_odbpostpro.py config.json --report-only        rebuild the report
"""
import os
import sys

# Abaqus/CAE runs scripts without defining __file__, so ask the code object.
HERE = os.path.dirname(os.path.abspath(sys._getframe().f_code.co_filename))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from odbpostpro.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(sys.argv))
