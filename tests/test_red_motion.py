"""End-to-end regression on the second, high-motion 1A take."""
import unittest
from unittest.mock import patch

import numpy as np

from copycat.analysis import calibration
from copycat.analysis.analyze import analyze
from copycat.physics.fingers import finger_report
from copycat.checks.linecheck import check_frames
from copycat.motion import ROOT
from copycat.checks.quality import metrics


class RedRecording(unittest.TestCase):
    def test_reconstruction(self):
        video = ROOT/"video_test"/"0eb6db2d04c503ee2de0a668c50bf137.mp4"
        if not video.is_file():
            self.skipTest("Red-ball take absent")
        spec = calibration.lookup(video,"1A")
        if not spec:
            self.skipTest("Recording changed or calibration absent")
        with patch.object(calibration,"reconstructed",wraps=calibration.reconstructed) as solve:
            clip = analyze(video,length_mode="fixed")
            points = solve.call_args.args[0]
        frames = clip.model_dump()["frames"]
        self.assertEqual(len(frames),284)
        report = metrics(clip)
        origin = calibration.filtered(points[:,[5,6]].mean(1),2)
        body = np.array([f["body"] for f in frames])
        shoulders = np.linalg.norm(body[:,5]-body[:,6],axis=1)
        self.assertLess(np.ptp(shoulders),.00004)
        elbow_xy = origin[:,None]+body[:,7:9,:2]*[1,-1]*spec["pixelsPerMeter"]
        self.assertLess(np.sqrt(np.mean(np.sum((elbow_xy-points[:,7:9])**2,axis=2))),65.)
        for side,base in (("L",91),("R",112)):
            # Fit consistency with the input detector, not independent truth.
            h = np.array([f[side] for f in frames])
            projected = origin[:,None]+h[:,:,:2]*[1,-1]*spec["pixelsPerMeter"]
            rms = np.sqrt(np.mean(np.sum((projected-points[:,base:base+21])**2,axis=2)))
            self.assertLess(rms,18.)
            hand = report["rig"][side]
            self.assertLess(hand["tipStepMm"]["max"],100.)
            self.assertLess(hand["fingerLengthErrorMm"]["max"],.04)
            self.assertGreater(hand["knuckleSpacingMm"]["min"],21.)
            self.assertLess(hand["knuckleSpacingMm"]["max"],24.)
        rope, = report["ropes"]
        self.assertLess(rope["secondDifferenceMm"],45.)
        self.assertLess(rope["turnsOver140"],40)
        for i,(frame,row) in enumerate(zip(clip.frames,frames)):
            self.assertAlmostEqual(frame.cord_length(0),spec["cordLength"],delta=1e-6)
            self.assertFalse(finger_report(row)["nearMm"],i)
        checked = check_frames(frames,spec)
        self.assertEqual(sum(r["passed"] is True for r in checked),9)
        self.assertFalse(any(r["passed"] is False for r in checked))
