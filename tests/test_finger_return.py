import unittest

import numpy as np

from copycat.checks.ballcheck import inspect_surface
from copycat.physics.cord import anchor, arc, fit_return
from copycat.analysis.calibration_spec import RopePlan
from copycat.physics.fingers import closest_pairs
from copycat.motion import CORD_RADIUS
from copycat.playback import sample


def exposure(t, ball, tip, tie):
    hand = [[0., 0., 0.] for _ in range(21)]
    hand[8], hand[10] = tip, tie
    return dict(t=t, R=hand, balls=[ball], axes=[[0., 0., 1.]],
                phase=["normal"], strings=[["R10", "Y0", "R8", "Y0"]])


class FingerReturn(unittest.TestCase):
    def setUp(self):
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
            locked = fit_return(f, 0, budget, 1)
            route = f["strings"][0]
            self.assertEqual([k for k in route if isinstance(k, str)], ["R10", "Y0", "R8", "Y0"])
            self.assertTrue(set(range(route.index("Y0"), len(route))) <= locked)
            xyz = np.array([anchor(f, k) for k in route])
            self.assertAlmostEqual(arc(xyz)[-1], budget, delta=1e-6)
        a, b = self.frames
        times = [2.31, *np.linspace(a["t"], b["t"], 33)]
        for result in sample(self.frames, [(0, 1, t) for t in times], surface=True):
            u = result["u"]
            def blend(key):
                return (1-u)*anchor(a, key)+u*anchor(b, key)
            path = np.array(result["surface"])
            dist = np.linalg.norm(path-blend("R8"), axis=1)
            j = dist.argmin()
            self.assertLess(dist[j], 1e-7)
            near = np.flatnonzero(np.linalg.norm((path-blend("Y0"))[:, :2], axis=1) < .0051)
            # Omit only the two segments incident to the common fingertip.
            first = path[near[near < j][-1]:j]
            second = path[j+1:near[near > j][0]+1]
            p, q = closest_pairs(first[:-1], first[1:], second[:-1], second[1:])
            self.assertGreater(np.linalg.norm(p-q, axis=1).min(), 2*CORD_RADIUS)
            shell, bearing = inspect_surface(a, b, result)
            self.assertGreaterEqual(shell, 0.)
            self.assertAlmostEqual(bearing, 0., delta=1e-8)

    def test_invalid_markers_and_length_are_rejected(self):
        with self.assertRaises(ValueError):
            fit_return(self.frames[0], 0, .1, 1)
        with self.assertRaises(ValueError):
            fit_return(self.frames[0], 0, .45, 0)
        event = dict(start=0, end=1, joint="R7", side=1, evidence="index")
        marks = dict(cordLength=.45, routes=[[0, ["R10", "Y0", "R8", "Y0"]]], fingerReturns=[event])
        with self.assertRaisesRegex(ValueError, "标定不符"):
            RopePlan(marks, len(self.frames))
        event["joint"] = "R8"
        marks["fingerReturns"].append(event)
        with self.assertRaisesRegex(ValueError, "覆盖"):
            RopePlan(marks, len(self.frames))
