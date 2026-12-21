import unittest
from types import SimpleNamespace

import numpy as np

from copycat.analysis.calibration import projected_depth, release_guides, round_loops
from copycat.physics.cord import anchor, arc, fit_slack
from copycat.physics.reach import ArmAnchor, compress_guides, fit_depth


def frame(*nodes):
    return dict(t=0., R=[[0.,0.,0.]]*21, L=[[.1,0.,0.]]*21,
                balls=[[.4,0.,.2]], strings=[["R10",*nodes,"Y0"]])


class ArmAnchorTests(unittest.TestCase):
    def test_arm_after_finger_and_expanded_loop(self):
        route = ["R10","L7","loop","arm","bend","Y0"]
        f = frame("L7",[.15,.04,0.],[.2,0.,.1],[.3,0.,0.])
        round_loops(f,route,["loop"])
        projected_depth(f)
        path = f["strings"][0]
        self.assertEqual(path[1],"L7")
        self.assertEqual(path[-3],(.2,0.,.1))
        self.assertAlmostEqual(path[-2][2],.15)
        self.assertTrue(all(0 < p[2] < .1 for p in path[2:-3]))
        locked = fit_slack(f,0,.6,adaptive=True)
        self.assertEqual([f["strings"][0][j] for j in sorted(locked)],
                         ["R10","L7",[.2,0.,.1],"Y0"])

    def test_compression_moves_the_guide_before_the_sleeve(self):
        for adaptive in (True,False):
            with self.subTest(adaptive=adaptive):
                f = frame([.1,.3,0.],[.2,.03,.1])
                round_loops(f,["R10","bend","arm","Y0"],[])
                projected_depth(f)
                compress_guides(f,.5)
                path = f["strings"][0]
                self.assertLess(path[1][1],.3)
                self.assertIsInstance(path[2],ArmAnchor)
                adjusted = list(path[2])
                self.assertLessEqual(arc(np.array([anchor(f,k) for k in path]))[-1],.5)
                locked = fit_slack(f,0,.55,adaptive=adaptive)
                self.assertEqual([f["strings"][0][j] for j in sorted(locked)],
                                 ["R10",adjusted,"Y0"])

    def test_sleeve_estimate_can_slide_within_budget_without_clipping_ball(self):
        route = ["R10","L7","arm","Y0"]
        f = frame("L7",[.2,0.,.1])
        round_loops(f,route,[])
        projected_depth(f)
        rope = SimpleNamespace(routes=[route], traced={}, offsets={}, budgets=[.462])
        fit_depth([f],SimpleNamespace(rope=rope),(np.array([.12]),np.array([.28])))
        self.assertEqual(f["balls"][0][2],.2)
        self.assertIsInstance(f["strings"][0][2],ArmAnchor)
        self.assertLessEqual(arc(np.array([anchor(f,k) for k in f["strings"][0]]))[-1],.462)

    def test_release_bend_between_two_visits_can_still_shorten(self):
        route = ["R10","arm","~L7","arm","Y0"]
        f = frame([.2,0.,.1],"~L7",[.2,0.,.1])
        release_guides(f,route)
        round_loops(f,route,[])
        projected_depth(f)
        path = f["strings"][0]
        before = path[2]
        compress_guides(f,.55)
        self.assertIsInstance(path[1],ArmAnchor)
        self.assertIsInstance(path[3],ArmAnchor)
        self.assertGreater(path[2][0],before[0])
