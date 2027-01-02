#!/usr/bin/env python3
"""What stands in for the surroundings in tests (system/chairsim, system/chairworld, sim/) is in no file that the chair's package is made from."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ReleaseRig(unittest.TestCase):
    def test_no_drawn_world_in_the_package(self):
        files = [f for d in ("manifest/chair", "manifest/chariot-chair", "system/chair", "deploy/ai64") for f in (ROOT / d).rglob("*") if f.is_file() and "__pycache__" not in f.parts]
        files += [f for d in ("VehicleProc", "GuardProc", "PerceptionProc", "DriveProc", "SignalsProc") for f in (ROOT / "apps" / d).rglob("*") if f.is_file()]
        self.assertGreater(len(files), 10)
        for f in files:
            self.assertIsNone(re.search(r"chairsim|chairworld|ChairWorld|//sim/|chariot_workbench", f.read_text(errors="replace")), f)

    def test_every_process_gives_its_rights_away(self):          # gen-fc writes a new process without it
        for f in (ROOT / "apps").glob("*/impl/BUILD.bazel"):
            self.assertIn('"//lib/rights"', f.read_text(), f)

    def test_the_search_finds_it_where_it_is(self):
        self.assertIn("chairsim", (ROOT / "manifest/sim/rig.py").read_text())


if __name__ == "__main__":
    unittest.main()
