"""End-to-end regression on the second, high-motion 1A take."""
import unittest
from unittest.mock import patch

import numpy as np

from copycat.analysis import calibration
from copycat.analysis.analyze import analyze
from copycat.physics.fingers import DISPLAY, finger_report, sampled_penetrations
from copycat.checks.linecheck import check_frames
from copycat.motion import ROOT
from copycat.checks.quality import metrics
from copycat.playback import sample


class RedRecording(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.video = ROOT/"tests"/"video_test"/"0eb6db2d04c503ee2de0a668c50bf137.mp4"
        if not cls.video.is_file():
            raise unittest.SkipTest("Red-ball take absent")
        cls.spec = calibration.lookup(cls.video,"1A")
        if not cls.spec:
            raise unittest.SkipTest("Recording changed or calibration absent")

    def test_reconstruction(self):
        spec = self.spec
        with patch.object(calibration,"reconstructed",wraps=calibration.reconstructed) as solve:
            clip = analyze(self.video,length_mode="fixed")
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

    def test_adaptive_left_index_wrap_at_3200_ms(self):
        frames = analyze(self.video,length_mode="adaptive").model_dump()["frames"]
        a,b = frames[96:98]
        for frame in (a,b):
            self.assertIsNotNone(frame["unresolved"])
            self.assertIn("L7",[k["joint"] for k in frame["strings"][0] if isinstance(k,dict)])

        # The two legs go back to the axle and stay on opposite sides of
        # L7. Both can clear the finger even if the entire wrap vanishes.
        times = [ms/1000 for ms in range(3200,3234)]+[b["t"]]
        queries = [(96,97,t) for t in times]
        reference = None
        for t,row in zip(times,sample(frames,queries,division=self.spec["division"],surface=True),strict=True):
            u = row["u"]
            hand = (1-u)*np.array(a["L"])+u*np.array(b["L"])
            axis = hand[8]-hand[6]
            axis /= np.linalg.norm(axis)
            for key in ("path","surface"):
                xyz = np.asarray(row[key])
                self.assertFalse(sampled_penetrations(a,b,u,xyz),(t,key))
                # Measure the signed turn in the moving finger cross-section.
                # Include both outgoing chords, independent of arc knot count.
                offset = xyz-hand[7]
                distance = np.linalg.norm(offset,axis=1)
                self.assertLess(distance.min(),1.1*DISPLAY[1],(t,key))
                near = np.flatnonzero(distance<5*DISPLAY[1])
                local = offset[max(0,near[0]-1):near[-1]+2]
                radial = local-np.outer(local@axis,axis)
                x,y = radial[:-1],radial[1:]
                turn = np.arctan2(np.cross(x,y)@axis,(x*y).sum(1)).sum()
                if reference is None:
                    reference = turn
                self.assertGreater(abs(turn),1.5*np.pi,(t,key,turn))
                self.assertAlmostEqual(turn,reference,delta=np.pi/2,msg=(t,key,turn))
