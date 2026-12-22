"""Exercise the skill CLI without a video, calibration or ONNX inference."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from copycat.checks.diagnostics import cord_pair
from copycat.demo import demonstration
from copycat.motion import CORD_RADIUS, ROOT, Motion, motion_json


class RenderedCordPair(unittest.TestCase):
    def test_alternating_depth_and_tangent_tubes_are_independent(self):
        # The two crossing edges are separated. The closest approach is in
        # the middle of the straight runs on either side of the crossings.
        d = 2*CORD_RADIUS
        u,v = np.array([[-4,3],[-.5,2.4],[.5,1.25],[.5,-1.25],[-.5,-2.4],[-4,-3]]).T
        h = v/np.sqrt(2)
        a = d*np.column_stack((u,h,h))
        b = d*np.column_stack((-u,h,-h))
        pair = cord_pair(a,b)
        self.assertEqual(pair["crossingCount"],2)
        self.assertTrue(pair["depthAlternates"])
        self.assertEqual(pair["segments"],[2,2])
        self.assertEqual(pair["clearanceMm"],0)
        self.assertAlmostEqual(pair["centerDistanceMm"],d*1000)
        first,last = pair["crossings"]
        self.assertGreater(first["depthDeltaMm"],0)
        self.assertAlmostEqual(first["depthDeltaMm"],-last["depthDeltaMm"])
        self.assertGreater(first["edgeDistanceMm"],pair["centerDistanceMm"])
        separate = cord_pair(a,b+[0,0,10*d])
        self.assertEqual(separate["crossingCount"],2)
        self.assertFalse(separate["depthAlternates"])
        self.assertGreater(separate["clearanceMm"],0)

    def test_vertex_crossing_tangency_and_hidden_links(self):
        a = [[-1,0,0],[0,0,0],[0,0,0],[1,0,0]]
        b = [[0,-1,0],[0,0,0],[0,1,0]]
        pair = cord_pair(a,b)
        self.assertEqual(pair["crossingCount"],1)
        self.assertEqual(pair["crossings"][0]["segments"],[2,1])
        self.assertAlmostEqual(pair["clearanceMm"],-2000*CORD_RADIUS)
        self.assertEqual(cord_pair(a,[[0,-1,0],[0,0,0],[1,-1,0]])["crossingCount"],0)
        self.assertEqual(cord_pair(a,a)["crossingCount"],0)
        self.assertIsNone(cord_pair([],b))
        self.assertIsNone(cord_pair(a,[[0,0,0]]*2))


class GeometryCheck(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        demo = demonstration()
        cls.frames = demo.model_dump()["frames"][:3]
        cls.data = dict(version="yoyo/3", name="短片", division="1A", source="estimate",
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
        self.assertNotIn("cordPair", mid)

    def test_two_cord_cross_mount_uses_both_bearings_and_budgets(self):
        frame = dict(self.frames[0], strings=[["R10","Y0"],["L10","Y0","Y1"]],
                     balls=[[0,-.5,.45],[.35,-.6,.45]], axes=[[0,0,1],[1,0,0]],
                     phase=["normal","normal"], wound=[0,0], unresolved=[.01,.36])
        clip = Motion(**dict(self.data, division="3A"), frames=[frame,dict(frame,t=.04)])
        self.motion.write_text(motion_json(clip), encoding="utf8")
        result = self.run_cli("--substeps", "4", "--at", ".02", ".04")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(self.report.read_text("utf8"))
        self.assertEqual(report["subframes"]["samples"], 6)
        self.assertLess(report["subframes"]["maxLengthErrorMm"], 1e-5)
        self.assertEqual(report["ballSweep"]["reviewIntervals"], [])
        surface = report["ballSurface"]
        self.assertEqual(surface["samples"], 10)
        self.assertEqual(surface["failedSeconds"], [])
        pairs = {(p["cord"],p["ball"]): p["minBearingClearanceMm"] for p in surface["pairs"]}
        self.assertEqual(set(pairs), {(0,0),(0,1),(1,0),(1,1)})
        self.assertEqual((pairs[0,0],pairs[1,1]), (0,0))
        self.assertLess(pairs[1,0], pairs[0,1])
        self.assertEqual([r["cord"] for r in report["player"]], [0,1,0,1])
        pair = report["player"][0]["cordPair"]
        self.assertEqual(pair,report["player"][1]["cordPair"])
        self.assertEqual(pair["ballDepthDeltaMm"],0)
        self.assertEqual(pair["crossingCount"],len(pair["crossings"]))
        for row in report["player"]:
            c = row["cord"]
            self.assertAlmostEqual(row["exposed"], clip.frames[0].cord_length(c))
            self.assertAlmostEqual(row["unresolved"], frame["unresolved"][c])
            self.assertEqual([p["bearingClearanceMm"] for p in row["ballClearances"]],
                             [pairs[c,0], pairs[c,1]])

    def test_ball_sweep_checks_the_interval_even_without_substeps(self):
        frame = dict(self.frames[0], strings=[["R10","Y0"],["L10","Y1"]],
                     balls=[[0,-.1,.45],[0,-.3,.45]], axes=[[0,0,1],[0,0,1]],
                     phase=None, wound=None)
        for side in ("L","R"):
            frame[side] = frame[side].copy()
            x,_,z = frame[side][10]
            frame[side][10] = [x,-.2,z]
        end = dict(frame,t=.04,balls=frame["balls"][::-1])
        clip = Motion(**dict(self.data,division="3A"),frames=[frame,end])
        self.motion.write_text(motion_json(clip), encoding="utf8")
        result = self.run_cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        sweep = json.loads(self.report.read_text("utf8"))["ballSweep"]
        self.assertEqual(sweep["reviewIntervals"], [0])
        self.assertEqual(sweep["fraction"], .5)
        self.assertLess(sweep["minClearanceMm"], 0)

    def test_invalid_time_and_existing_output(self):
        result = self.run_cli("--at", str(self.data["duration"]))
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.report.exists())
        self.report.write_bytes(b"original")
        self.assertNotEqual(self.run_cli().returncode, 0)
        self.assertEqual(self.report.read_bytes(), b"original")
