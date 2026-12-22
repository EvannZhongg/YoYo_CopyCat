import unittest
from unittest.mock import patch

import numpy as np

from copycat.checks.ballcheck import clearance
from copycat.checks.diagnostics import player_checks, weight_track
from copycat.motion import CATALOG, DIVISIONS, ball_profile
from copycat.playback import sample
from copycat.physics.collision import ball_radius, freehand_bounds
from copycat.physics.surface import registration_candidates


class FreehandClearance(unittest.TestCase):
    def test_calibrated_grip_search_keeps_both_swept_endpoints(self):
        frame = dict(body=[[0.,0.,0.]]*17, L=[[.1,.2,.3]]*21, R=[[-.1,.2,.3]]*21,
                     balls=[[0.,-.2,.43]], weight=[-.15,.2,.38], strings=[["CW","R7","Y0"]])
        trials = list(registration_candidates(frame,0,calibrated=True,transfer=False))
        self.assertTrue(trials)
        for trial in trials:
            self.assertEqual(trial["weight"],[-.15,.2,.38])
            self.assertEqual(trial["balls"],[[0.,-.2,.43]])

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

    def test_player_and_shell_use_the_selected_profile(self):
        frames = [dict(t=t, body=[[0.,1.,0.]]*17, axes=[[0.,0.,1.]], balls=[[0.,0.,0.]],
                       L=[[1.,1.,1.]]*21, R=[[-1.,1.,1.]]*21,
                       weight=[.1,0.,.06], strings=[["CW","Y0"]]) for t in (0.,.1)]
        def draw():
            return sample(frames,[(0,1,.05)],division="5A",surface=True)[0]["surface"]

        original = draw()
        row, = player_checks(frames,[.05],division="5A")
        # The production divisions share a profile. Give just one of them a
        # wider cup to catch a fixed profile in either Python or the JS sampler.
        alternate = dict(ball_profile("5A"), diameter=76, width=54)
        segment = [[.032,0.,.018],[.033,0.,.018]]
        center, axis = frames[0]["balls"][0],frames[0]["axes"][0]
        self.assertGreater(clearance(segment,center,axis,ball_profile("5A"))[0],0)
        with patch.dict(CATALOG["profiles"],trial=alternate), patch.dict(DIVISIONS["5A"],profile="trial"):
            self.assertNotEqual(draw(),original)
            self.assertLess(clearance(segment,center,axis,ball_profile("5A"))[0],0)
            changed, = player_checks(frames,[.05],division="5A")
            self.assertLess(changed["ballHeadClearanceMm"],row["ballHeadClearanceMm"])

    def test_repeated_exposure(self):
        frames = self.crossing(.39)
        for frame in frames:
            frame["weight"] = [.12,0.,.4]
            frame["balls"][0][0] = .12
        freehand_bounds(frames,"5A")
        self.assertGreater(weight_track(frames,ball_radius("5A"))["ball"]["minClearanceMm"],0)
