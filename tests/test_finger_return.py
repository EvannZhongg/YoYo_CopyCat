import unittest
from unittest.mock import patch

import numpy as np

from copycat.checks.ballcheck import inspect_surface
from copycat.physics.cord import Groove, anchor, arc, finger_return, fit_return
from copycat.analysis.calibration_spec import RopePlan
from copycat.physics.fingers import DISPLAY, closest_pairs, sampled_penetrations
from copycat.physics.surface import project
from copycat.motion import CATALOG, CORD_RADIUS, DIVISIONS, GEOMETRY, ball_profile
from copycat.playback import sample


def exposure(t, ball, tip, tie):
    hand = [[0., 0., 0.] for _ in range(21)]
    hand[5:9] = [[tip[0],tip[1]+y,tip[2]] for y in (.086,.045,.019,0.)]
    hand[9:13] = [[tie[0],tie[1]+y,tie[2]] for y in (.045,0.,-.029,-.05)]
    return dict(t=t, R=hand, L=[[1.,1.,1.]]*21, balls=[ball], axes=[[0., 0., 1.]],
                phase=["normal"], strings=[["R10", "Y0", "R8", "Y0"]])


class FingerReturn(unittest.TestCase):
    def setUp(self):
        self.groove = Groove.for_division("1A")
        # Isolate the mount in exposures 69 and 70 of the red-ball take.
        self.frames = [
            exposure(2.3, [.08995, -.23544, .56184], [.05446, -.2015, .49792],
                     [.02097, -.20665, .488]),
            exposure(2.333333, [.05938, -.25391, .58392], [.05324, -.18987, .50082],
                     [.01918, -.19803, .49]),
        ]

    def test_length_support_and_drawn_return(self):
        budget = .45
        for f in self.frames:
            locked = fit_return(f, 0, budget, 1, groove=self.groove)
            route = f["strings"][0]
            self.assertEqual([k for k in route if isinstance(k, str)], ["R10", "Y0", "R8", "Y0"])
            self.assertTrue(set(range(route.index("Y0"), len(route))) <= locked)
            route, _ = project(f, 0, budget=budget, adaptive=False)
            f["strings"][0] = route
            xyz = np.array([anchor(f, k) for k in route])
            self.assertAlmostEqual(arc(xyz)[-1], budget, delta=1e-6)
        a, b = self.frames
        times = [2.31, *np.linspace(a["t"], b["t"], 33)]
        for result in sample(self.frames, [(0, 1, t) for t in times], division="1A", surface=True):
            u = result["u"]
            def blend(key):
                return (1-u)*anchor(a, key)+u*anchor(b, key)
            path = np.array(result["surface"])
            dist = np.linalg.norm(path-blend("R8"), axis=1)
            j = dist.argmin()
            self.assertFalse(sampled_penetrations(a,b,u,path))
            self.assertAlmostEqual(dist[j], DISPLAY[1], delta=.0004)
            near = np.flatnonzero(np.linalg.norm((path-blend("Y0"))[:, :2], axis=1) < .0051)
            # Split at the turn on the finger pad.
            first = path[near[near < j][-1]:j]
            second = path[j+1:near[near > j][0]+1]
            p, q = closest_pairs(first[:-1], first[1:], second[:-1], second[1:])
            self.assertGreater(np.linalg.norm(p-q, axis=1).min(), 2*CORD_RADIUS)
            shell, bearing = inspect_surface(a, b, result, ball_profile("1A"))
            self.assertGreaterEqual(shell, 0.)
            self.assertAlmostEqual(bearing, 0., delta=1e-8)

    def test_return_guides_follow_the_inner_wall_and_gap(self):
        f = exposure(0.,[0.,0.,0.],[.1,0.,.12],[.2,0.,0.])
        profile = dict(ball_profile("1A"),diameter=70,width=40,gap=3.5,wallMidRatio=.85)
        with patch.dict(CATALOG["profiles"],trial=profile), patch.dict(DIVISIONS["1A"],profile="trial"):
            groove = Groove.for_division("1A")
            _,inner,outer,*_ = finger_return(f,0,1,groove)
            slot = profile["gap"]/2000-CORD_RADIUS-GEOMETRY["grooveMarginMm"]/1000
            self.assertAlmostEqual(inner[2],slot/2,delta=1e-7)
            slope = (profile["width"]*GEOMETRY["wallMidWidthRatio"]-profile["gap"])/(
                profile["diameter"]*(profile["wallMidRatio"]-GEOMETRY["throatRatio"]))
            self.assertAlmostEqual(outer[2],slot+slope*(outer[0]-inner[0]),delta=1e-7)
            f["R"][8] = [.033,0.,0.]
            with self.assertRaisesRegex(ValueError,"杯缘"):
                finger_return(f,0,1,groove)

    def test_invalid_markers_and_length_are_rejected(self):
        with self.assertRaises(ValueError):
            fit_return(self.frames[0], 0, .1, 1, groove=self.groove)
        with self.assertRaises(ValueError):
            fit_return(self.frames[0], 0, .45, 0, groove=self.groove)
        event = dict(start=0, end=1, joint="R7", side=1, evidence="index")
        marks = dict(cordLength=.45, guides={}, routes=[[0, ["R10", "Y0", "R8", "Y0"], None]], fingerReturns=[event])
        with self.assertRaisesRegex(ValueError, "标定不符"):
            RopePlan(marks, len(self.frames), ["R10"], 0, free_end=False)
        event["joint"] = "R8"
        marks["fingerReturns"].append(event)
        with self.assertRaisesRegex(ValueError, "覆盖"):
            RopePlan(marks, len(self.frames), ["R10"], 0, free_end=False)
