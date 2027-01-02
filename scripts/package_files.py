#!/usr/bin/env python3
"""The files beside the programs that the chair's perception needs: its calibration. See manifest/chair/settings.py.

  package_files.py PERCEPTION DIR                 copies them into a release: the folder in which the processes start (install/<machine>/releases/local)
  package_files.py PERCEPTION --assets CONFIG     prints the --asset arguments for theia release-swp; CONFIG: the folder with
                                                  config/<process>.json that `theia manifest` wrote, in the folder of its machine.
                                                  The updater takes a release's settings from manifest/<machine>/ of the package and
                                                  from nowhere else: a config/ folder of the package is dropped without a word
PERCEPTION: a checkout of chariot-perception at the commit of the lock.
"""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from manifest.chair.settings import CALIBRATION  # noqa: E402


def files(perception):
    return [ROOT / "config/geometry/cameras/rig_poses.json", Path(perception) / "calib/lenses.json"]


def main(argv):
    if len(argv) == 3 and argv[1] == "--assets":
        config = Path(argv[2]) / "perception.json"
        if not config.is_file():
            sys.exit("%s is missing: theia manifest first" % config)
        print(" ".join(["--asset %s:%s" % (f, CALIBRATION) for f in files(argv[0])] + ["--asset %s:manifest/%s" % (config, config.parents[1].name)]))
    elif len(argv) == 2:
        to = Path(argv[1]) / CALIBRATION
        to.mkdir(parents=True, exist_ok=True)
        for f in files(argv[0]):
            shutil.copy2(f, to)
    else:
        sys.exit(__doc__)


main(sys.argv[1:])
