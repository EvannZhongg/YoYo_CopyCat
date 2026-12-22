import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from typing import get_args
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import package_release
from copycat.motion import DIVISIONS, Division, ROOT


class Distribution(unittest.TestCase):
    def test_manifest_matches_protocol_and_solver_capabilities(self):
        self.assertEqual(set(DIVISIONS), set(get_args(Division)))
        self.assertEqual({k:v["calibrationMode"] for k,v in DIVISIONS.items()},
                         {"1A":"layered","2A":"paired","3A":"paired","4A":"layered","5A":"layered"})
        self.assertEqual({k for k,v in DIVISIONS.items() if v.get("pairedCords")},{"2A","3A"})
        self.assertEqual({k for k,v in DIVISIONS.items() if v.get("looping")},{"2A"})
        for key, expected in {
            "lengthSolver": set(DIVISIONS),
            "surfacePlayback": set(DIVISIONS),
            "counterweight": {"5A"},
            "freeEnd": {"4A"},
        }.items():
            self.assertEqual({d for d, spec in DIVISIONS.items() if spec[key]}, expected)

    def test_agent_entry_point_handles_paths_without_shell_expansion(self):
        with TemporaryDirectory() as folder:
            output = Path(folder) / "中文 & (1) 摘要.json"
            cmd = ["node", ROOT/"yoyo.mjs", "summarize", "motion.json", "-o", output]
            subprocess.run(cmd, cwd=folder, check=True, capture_output=True)
            self.assertEqual(json.loads(output.read_bytes())["division"], "1A")
            self.assertNotEqual(subprocess.run(cmd, cwd=folder, capture_output=True).returncode, 0)

    def test_package_whitelist_and_exclusive_output(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            with patch.object(package_release, "ROOT", root):
                for name in ("copycat/__init__.py", "skills/yoyo-analysis/scripts/sample.mjs",
                             "data/private/motion.json", "models/end2end.onnx", "scratch/note.py",
                             "calibrations/sample/observations.json", "calibrations/sample/hypotheses.json",
                             "calibrations/sample/constraints.json", "calibrations/sample/review.json",
                             "calibrations/dual/paired.json",
                             "dist/assets/player.js", "copycat/__pycache__/test.pyc"):
                    path = root/name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.touch()
                for path in package_release.runtime_files(False):
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.touch()
                output = root/"test.zip"
                package_release.package(output)
                with self.assertRaises(FileExistsError):
                    package_release.package(output)
                with ZipFile(output) as archive:
                    names = {name.removeprefix("YoYo-CopyCat/") for name in archive.namelist()}
                    self.assertTrue({"dist/assets/player.js", "skills/yoyo-analysis/scripts/sample.mjs",
                                     "web/groove.js", "yoyo.mjs", "copycat/__init__.py"} <= names)
                    self.assertEqual({n for n in names if n.startswith("calibrations/")},
                                     {f"calibrations/sample/{layer}.json" for layer in
                                      ("observations","hypotheses","constraints")} | {"calibrations/dual/paired.json"})
                    self.assertFalse(any(n.startswith(("data/", "scratch/", "models/end2end.",
                                                       "copycat/__pycache__")) for n in names))
