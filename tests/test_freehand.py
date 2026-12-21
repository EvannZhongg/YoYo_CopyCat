import unittest

import numpy as np

from copycat.checks.diagnostics import weight_track
from copycat.physics.collision import ball_radius, freehand_bounds


class FreehandClearance(unittest.TestCase):
    def crossing(self, z):
        return [dict(body=np.zeros((17,3)), balls=[[x,0.,z]], weight=[-x,0.,.4])
                for x in (-.12,.12)]

    def test_swept_crossing_preserves_layer_and_measurements(self):
        for z in (.39,.4,.41):
            frames = self.crossing(z)
            radius = ball_radius("5A")
            self.assertEqual(weight_track(frames,radius)["ball"]["reviewIntervals"],[0])
            lo,hi = freehand_bounds(frames,"5A")
            self.assertGreater(weight_track(frames,radius)["ball"]["minClearanceMm"],0)
            for i,frame in enumerate(frames):
                original = self.crossing(z)[i]
                self.assertEqual(frame["weight"],original["weight"])
                self.assertEqual(frame["balls"][0][:2],original["balls"][0][:2])
                self.assertTrue(z-.08 <= lo[i] <= hi[i] <= z+.08)
                if z<.4:
                    self.assertLess(hi[i],.4)
                else:
                    self.assertGreater(lo[i],.4)

    def test_clear_oblique_pass_survives_depth_fit(self):
        frames = self.crossing(.39)
        frames[1]["balls"][0][2] = .55
        lo,hi = freehand_bounds(frames,"5A")
        self.assertEqual([f["balls"][0][2] for f in frames],[.39,.55])
        for bound in (lo,hi):
            for frame,z in zip(frames,bound):
                frame["balls"][0][2] = z
            self.assertGreater(weight_track(frames,ball_radius("5A"))["ball"]["minClearanceMm"],0)

    def test_repeated_exposure(self):
        frames = self.crossing(.39)
        for frame in frames:
            frame["weight"] = [.12,0.,.4]
            frame["balls"][0][0] = .12
        freehand_bounds(frames,"5A")
        self.assertGreater(weight_track(frames,ball_radius("5A"))["ball"]["minClearanceMm"],0)
