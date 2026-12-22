import unittest
from unittest.mock import patch

import numpy as np

from copycat.physics.cord import Groove, anchor, arc, constrain, fit_slack, fit_trace
from copycat.physics.armcord import arm_gaps, project
from copycat.physics.surface import recheck_arms
from copycat.physics.dynamics import motion_target, settle
from copycat.motion import CATALOG, CORD_RADIUS, DIVISIONS, GEOMETRY, ball_profile
from copycat.checks.quality import rope_metrics


def exposure(t, ball, *guides):
    right = [[2., 2., 2.]]*21
    right[10] = [0., 0., 0.]
    return dict(t=t, body=[[2., 2., 1.]]*17, R=right, L=[[3., 3., 3.]]*21, balls=[ball],
                axes=[[0., 0., 1.]], strings=[["R10", *guides, "Y0"]], confidence=[1.])


def positions(f, index=0):
    return np.array([anchor(f, key) for key in f["strings"][index]])


class RopeDynamics(unittest.TestCase):
    def test_nonuniform_time_and_winding(self):
        # The point 20 cm from the tie does not slide when the far end
        # winds up. A material point inside the cup has no temporal target.
        frames = [dict(t=0., strings=[[[0.,0.,0.], [1.,0.,0.]]]),
                  dict(t=.04),
                  dict(t=.1, strings=[[[.1,0.,0.], [.2,0.,0.], [.6,0.,0.]]])]
        target, overlap = motion_target(frames,1,0,np.array([.2,.8]))
        np.testing.assert_array_equal(overlap,[True,False])
        np.testing.assert_allclose(target[0],[.24,.5*9.81*.04*.06])

    def test_temporal_solve_smooths_unsupported_kink_and_holds_pins(self):
        frames = [exposure(i/30,[.4,0.,0.],[x,-.1,0.])
                  for i,x in enumerate((.15,.16,.17,.24,.19,.20,.21))]
        locks = {i:fit_slack(f,0,.57) for i,f in enumerate(frames)}
        before = rope_metrics(frames)
        settle(frames,0,np.full(len(frames),.57),locks,None,groove=Groove.for_division("1A"))
        after = rope_metrics(frames)
        self.assertLess(after["secondDifferenceMm"],before["secondDifferenceMm"]*.5)
        self.assertGreater(before["turnsOver90"],0)
        self.assertEqual(after["turnsOver90"],0)
        for f in frames:
            p = positions(f)
            self.assertAlmostEqual(arc(p)[-1],.57,delta=1e-6)
            np.testing.assert_array_equal(p[[0,-1]],[[0.,0.,0.],[.4,0.,0.]])
            d = np.diff(p,axis=0)
            self.assertTrue(((d[:-1]*d[1:]).sum(1)>0).all())

    def test_vertical_raw_swing_and_independent_second_cord(self):
        frames = [exposure(i/30,[0.,-.25,0.]) for i in range(5)]
        for f in frames:
            f["L"][10] = [1.,0.,0.]
            f["balls"].append([1.,-.3,0.])
            f["axes"].append([0.,0.,1.])
            f["strings"].append(["L10","Y1"])
            f["confidence"].append(1.)
        constrain(frames,"3A",length_mode="fixed",cord_lengths=[1.12])
        for f in frames:
            for index in (0,1):
                p = positions(f,index)
                self.assertAlmostEqual(arc(p)[-1],1.12,delta=1e-6)
                self.assertGreater(np.ptp(p[:,0]),.05)
                np.testing.assert_allclose(p[[0,-1],0],index)

    def test_both_cords_follow_the_division_profile_without_leaking_between_solves(self):
        def solve():
            f = exposure(0.,[.41,0.,.14])
            f["L"][10] = [0.,1.,0.]
            f["balls"].append([.41,1.,.14])
            f["axes"].append([0.,0.,1.])
            f["strings"].append(["L10","Y1"])
            f["confidence"].append(1.)
            constrain([f],"3A",cord_lengths=[.65])
            return np.array([positions(f,i)[-3:-1]-f["balls"][i] for i in range(2)])

        original = solve()
        trial = dict(ball_profile("3A"),diameter=68,gap=2.5)
        with patch.dict(CATALOG["profiles"],trial=trial), patch.dict(DIVISIONS["3A"],profile="trial"):
            moved = solve()
            self.assertFalse(np.allclose(moved,original))
            np.testing.assert_allclose(moved[0],moved[1],atol=1e-7)
            rim, throat = moved[0]
            margin = GEOMETRY["grooveMarginMm"]/1000
            self.assertGreater(np.linalg.norm(rim[:2]),trial["diameter"]/2000+CORD_RADIUS)
            self.assertAlmostEqual(np.linalg.norm(throat[:2]),
                                   trial["diameter"]/2000*GEOMETRY["throatRatio"]+margin,delta=1e-7)
            self.assertLessEqual(abs(throat[2])+CORD_RADIUS+margin,trial["gap"]/2000+1e-7)
        np.testing.assert_allclose(solve(),original)

    def test_traced_junction_respects_the_selected_slot(self):
        route = ["R10","bend","Y0","bend","Y0"]
        f = exposure(0.,[.2,0.,.1],[.15,0.,0.],"Y0",[.15,0.,0.])
        profile = dict(ball_profile("1A"),diameter=68,gap=2.5)
        with patch.dict(CATALOG["profiles"],trial=profile), patch.dict(DIVISIONS["1A"],profile="trial"):
            groove = Groove.for_division("1A")
            fit_trace(f,0,route,.5,.001,groove=groove,adaptive=True)
            p = positions(f)
            np.testing.assert_array_equal(p[1],p[3])
            self.assertAlmostEqual(p[2,2]-p[1,2],.05*groove.slot/groove.throat,delta=1e-7)

    def test_image_crossing_keeps_order_and_depth_lock(self):
        route = ["R10","a","b","Y0"]
        length = .2+2*np.sqrt(.2**2+.2**2)
        order = {}
        for z in (.1,-.1):
            f = exposure(0.,[.2,0.,0.],[.2,.2,0.],[0.,.2,0.])
            order = fit_trace(f,0,route,length,.001,{"a":z},order,groove=Groove.for_division("1A"))
            p = positions(f)
            a,b,c,d = p
            u,v = np.linalg.solve(np.stack([b-a,c-d],axis=1)[:2],(c-a)[:2])
            self.assertGreater((a+u*(b-a)-c-v*(d-c))[2],2*CORD_RADIUS)
            self.assertAlmostEqual(p[1,2],z/1000,delta=1e-7)
            self.assertAlmostEqual(arc(p)[-1],length,delta=1e-6)

    def test_arm_reaction_on_second_cord_keeps_the_first_unchanged(self):
        f = exposure(0.,[.2,0.,0.])
        f["body"][5:11] = [[0.,.5,.25],[2.,2.,1.],[0.,.1,.25],
                            [2.,2.,1.],[0.,-.2,.25],[2.,2.,1.]]
        f["L"][10] = [-.3,0.,.25]
        f["balls"].append([.3,0.,.25])
        f["strings"].append(["L10",[-.15,.1,.25],[0.,0.,.28],[.15,.1,.25],"Y1"])
        body = np.array(f["body"])
        before = positions(f,1)
        self.assertLess(arm_gaps(body,before)[0].min(),0)
        # A post-contact mesh can re-enter the sleeve even with no
        # intervening samples. Report the cord that actually hit it.
        with self.assertRaisesRegex(ValueError, "第 0 帧第 2 根绳"):
            recheck_arms([f], {"division":"2A"}, None, index=1)
        project(f,index=1)
        after = positions(f,1)
        self.assertGreater(arm_gaps(body,after)[0].min(),0)
        self.assertAlmostEqual(arc(before)[-1],arc(after)[-1],delta=1e-6)
        np.testing.assert_array_equal(after[[0,-1]],before[[0,-1]])
        self.assertEqual(f["strings"][0],["R10","Y0"])
