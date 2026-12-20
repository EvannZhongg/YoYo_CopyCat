"""Exercise the skill CLI without a video, calibration or ONNX inference."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from copycat.demo import demonstration
from copycat.motion import ROOT, Motion, motion_json


class GeometryCheck(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        demo = demonstration()
        cls.frames = demo.model_dump()["frames"][:3]
        cls.data = dict(version="yoyo/2", name="短片", division="1A", source="estimate",
                        fps=60, duration=.05, steps=[demo.steps[0].model_dump()])

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.motion = Path(folder.name) / "motion.json"
        self.report = Path(folder.name) / "geometry.json"
        self.motion.write_text(motion_json(Motion(**self.data, frames=self.frames)), encoding="utf8")

    def run_cli(self, *args):
        script = ROOT / "skills/yoyo-analysis/scripts/diagnose.py"
        return subprocess.run([sys.executable, script, self.motion, "--report", self.report, *args],
                              capture_output=True, encoding="utf8", cwd=self.motion.parent)

    def test_source_and_interpolation(self):
        end = self.frames[1]["t"]
        result = self.run_cli("--substeps", "4", "--at", str(end/2), str(end))
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(self.report.read_text("utf8"))
        self.assertEqual(len(report["sourceFrames"]), 3)
        self.assertEqual(report["ballTracks"][0]["missingConfidenceFrames"], [0, 1, 2])
        self.assertEqual(report["ballTracks"][0]["zeroConfidenceFrames"], [])
        self.assertEqual(report["subframes"]["samples"], 6)
        self.assertEqual(report["ballSurface"]["samples"], 9)
        mid, frame = report["player"]
        self.assertEqual(mid["between"], [0, 1])
        self.assertAlmostEqual(mid["fraction"], .5)
        self.assertEqual(frame["between"], [1, 1])
        self.assertNotIn("passed", mid)

    def test_invalid_time_and_existing_output(self):
        result = self.run_cli("--at", str(self.data["duration"]))
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.report.exists())
        self.report.write_bytes(b"original")
        self.assertNotEqual(self.run_cli().returncode, 0)
        self.assertEqual(self.report.read_bytes(), b"original")
