import unittest

import numpy as np
from pydantic import ValidationError

from copycat.analysis.cups import compare_cups, cup_pair
from copycat.physics.axle import AxlePlan, audit_axes, fixed_axes
from copycat.physics.cord import Groove
from copycat.demo import demonstration
from copycat.physics.dynamics import guide_rim
from copycat.motion import Motion


class AxleTests(unittest.TestCase):
    def test_cup_centres_are_measured_in_the_unmirrored_image(self):
        image = np.zeros((100, 100, 3), np.uint8)
        image[37:48, 37:48] = 255
        image[53:64, 53:64] = 255
        pair = cup_pair(image, [50, 50, 1], "1A", 800)
        self.assertEqual(pair["centersPx"], [[42, 42], [58, 58]])
        self.assertEqual(pair["angleDeg"], 135)
        self.assertIsNone(cup_pair(image, [50, 50, 0], "1A", 800))
        self.assertIsNone(cup_pair(image, [5, 50, 1], "1A", 800))
        image[53:64, 53:64] = 0
        self.assertIsNone(cup_pair(image, [50, 50, 1], "1A", 800))

    def test_image_evidence_flags_front_default_even_when_plan_matches(self):
        image = np.full((100, 100, 3), 255, np.uint8)
        image[34:43, 34:67] = 0
        image[58:67, 34:67] = 0
        pair = cup_pair(image, [50, 50, 1], "5A", 800)
        self.assertEqual(pair["angleDeg"], 90)
        axes = [[0, 0, 1], [0, -1, 0], [1, 0, 0], [0, 1, 0]]
        report = compare_cups([pair, pair, pair, None], axes)
        self.assertEqual(report["measured"], 3)
        self.assertEqual(report["reviewFrames"], [0, 2])
        self.assertEqual([r["errorDeg"] for r in report["samples"]], [None, 0, 90])
        self.assertEqual(compare_cups([dict(angleDeg=179)], [[1,0,0]])["samples"][0]["errorDeg"], 1)

    def test_explicit_turn_leaves_both_holds_constant(self):
        plan = AxlePlan(axis=[0,0,2],evidence="近圆端面",
                        turns=[dict(start=2,end=5,axis=[-1,0,-1],evidence="持续可见的杯口转向")])
        a = np.array(plan.track(8))
        np.testing.assert_allclose(np.linalg.norm(a,axis=1),1)
        np.testing.assert_allclose(np.degrees(np.arctan2(a[:,0],a[:,2])),
                                   [0,0,0,15,30,45,45,45],atol=1e-6)
        frames = [dict(axes=[v]) for v in a]
        frames[1]["axes"] = [[1,0,0]]
        self.assertEqual(audit_axes([f["axes"][0] for f in frames],plan,a)["mismatchedFrames"],[1])

    def test_identical_axis_ends_and_invalid_turns(self):
        turn = dict(start=1,end=3,axis=[0,0,-1],evidence="端面标记")
        def track(**changes):
            return AxlePlan.model_validate(dict(axis=[0,0,1],evidence="正面",turns=[turn])|changes).track(6)
        self.assertEqual(track(),[[0,0,1]]*6)
        for bad in [dict(axis=[0,0,0]),dict(axis=[np.nan,0,1]),dict(evidence=" "),
                    dict(turns=[turn,turn]),dict(turns=[turn|dict(start=3)]),
                    dict(turns=[turn|dict(end=6)]),dict(turns=[turn|dict(evidence="")])]:
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                track(**bad)

    def test_mandatory_unit_axes(self):
        clip = demonstration().model_dump()
        clip["frames"] = clip["frames"][:2]
        for axes in (None,[],[[0,0,2]],[[0,0,-1]],[[0,0,1],[0,0,1]]):
            clip["frames"][1]["axes"] = axes
            with self.subTest(axes=axes),self.assertRaises(ValidationError):
                Motion.model_validate(clip)
        self.assertEqual(fixed_axes("2A"),[[1,0,0]]*2)
        self.assertEqual(fixed_axes("3A"),[[0,0,1]]*2)

    def test_entry_projection_and_steep_approach(self):
        n = np.array([.6,0,.8])
        p = np.array([[.04,0,-.03],[.04,0,.07],[.04,0,-.09]])
        groove = Groove.for_division("1A")
        p[:,2] = groove.throat_depth(p,np.zeros(3),n)
        self.assertAlmostEqual(p[0,2],-.03)
        limit = groove.slot/groove.throat*np.linalg.norm(np.cross(p,n),axis=1)
        self.assertTrue(np.all(abs(p@n) <= limit+1e-10))
        path = ["R10",None,None,None,"Y0"]
        free = np.array([False,True,True,True,False])
        p = np.array([[0,.1,-.11],[0,.045,-.06],[0,.01,-.04],[0,0,-.02],[0,0,0]])
        before = p.copy()
        guide_rim(p,path,free,[0,0,1],.05,groove=groove)
        np.testing.assert_equal(before,p)
        mask = guide_rim(p,path,free,[0,0,1],.25,groove=groove)
        np.testing.assert_equal(p[[0,-1]],before[[0,-1]])
        self.assertAlmostEqual(p[2,1],groove.rim)
        self.assertLess(abs(p[3,2]),.001)
        self.assertFalse(mask[2] or mask[3])
