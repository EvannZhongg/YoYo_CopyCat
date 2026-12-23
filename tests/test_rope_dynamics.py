import copy
import unittest
from unittest.mock import patch

import numpy as np

from copycat.analysis.calibration_spec import CalibrationPlan
from copycat.physics.cord import Groove, anchor, arc, constrain, fit_slack, fit_trace
from copycat.physics.armcord import arm_gaps, project
from copycat.physics.surface import recheck_arms
from copycat.physics.dynamics import _project, _refine_windows, _window_graph, motion_target, settle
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
    def test_window_couples_remeshed_neighbors_in_one_step(self):
        frames = [exposure(0.,[.4,0.,0.],[.1,0.,0.],[.3,0.,0.]),
                  exposure(.04,[.4,.02,0.],[.2,.02,0.]),
                  exposure(.1,[.4,0.,0.],[.2,0.,0.])]
        frames[1]["R"][10] = [0.,.02,0.]
        paths = {i:positions(f) for i,f in enumerate(frames)}
        records = {i:(None,np.array([False]+[True]*(len(p)-2)+[False])) for i,p in paths.items()}
        sections = {0:slice(0,4),1:slice(4,7),2:slice(7,10)}
        graph = _window_graph(frames,0,paths,sections,records,paths)
        # The centre sample lies between the two free knots of frame 0.
        # Cross-frame blocks come only from the time residual.
        s = arc(paths[1])[1]
        u = (s-.1)/.2
        np.testing.assert_allclose(graph.info[2,:2],-1.5*.6*np.array([1-u,u]))
        self.assertLess(graph.info[2,3],0)
        delta = graph.solve([(section,.6,True) for section in sections.values()])
        self.assertLess(delta[5,1],0.)
        self.assertGreater(delta[1,1],0.)
        self.assertGreater(delta[8,1],0.)
        np.testing.assert_array_equal(delta[:,2],0.)

    def test_isolated_wrong_side_uses_neighbors_without_spending_their_length(self):
        # Each two-leg bend has the right length on either side. A
        # length-preserving linearized XY step cannot flip this symmetric V.
        frames = [exposure(t,[.4,0.,0.],[.2,y,0.])
                  for t,y in zip((0.,.04,.1),(.1,-.1,.1))]
        budgets = [arc(positions(f))[-1] for f in frames]
        marks = dict(status="partial",lines=[[[0,200],[100,150],[200,200]]])
        spec = CalibrationPlan(dict(
            sha256="a"*64,division="1A",fps=30,name="bend",pixelsPerMeter=500,
            cordLength=budgets[0],lengthMode="fixed",ball=[[200,200,1]]*3,
            grips=[[0,0,200,200,0]],axle=dict(axis=[0,0,1],evidence="front",turns=[]),
            observations=[dict(marks,frame=0),dict(frame=1,status="not_visible",lines=[]),
                          dict(marks,frame=2)],
            depth=[dict(frame=0,shoulderYawDeg=0,rightZ=0,leftZ=0,ballZ=0)],
            steps=[dict(startFrame=0,title="test",note="test")],
            routes=[dict(startFrame=0,nodes=["R10","Y0"])]))
        locks = {i:set() for i in range(3)}
        groove = Groove.for_division("1A")
        seed = copy.deepcopy(frames)
        with patch("copycat.physics.dynamics._refine_windows"):
            settle(seed,0,budgets,locks,spec,groove=groove)
        self.assertLess(positions(seed[1])[1,1],0.)
        settle(frames,0,budgets,locks,spec,groove=groove)
        for f,budget in zip(frames,budgets):
            self.assertGreater(positions(f)[1,1],.09)
            self.assertAlmostEqual(arc(positions(f))[-1],budget,delta=1e-6)

    def test_quiet_windows_are_skipped_and_failed_projection_is_atomic(self):
        frames = [exposure(i/30,[.4,0.,0.],[.2,.1,0.]) for i in range(3)]
        records = {i:(None,np.array([False,True,False])) for i in range(3)}
        budgets = [arc(positions(f))[-1] for f in frames]
        groove = Groove.for_division("1A")
        with patch("copycat.physics.dynamics._solve_window") as solve:
            _refine_windows(frames,0,budgets,records,groove)
            solve.assert_not_called()
        frames[1]["strings"][0][1][1] = -.1
        original = copy.deepcopy(frames)
        # A trial has already adjusted the centre by the time the last
        # exposure fails. None of its partial results may reach the input.
        def fail_last(p,f,*args):
            return f is not frames[2] and _project(p,f,*args)
        with patch("copycat.physics.dynamics._project",side_effect=fail_last) as project:
            _refine_windows(frames,0,budgets,records,groove)
            self.assertGreaterEqual(project.call_count,3)
        self.assertEqual(frames,original)

    def test_whole_edge_contact_triggers_window_with_pinned_neighbors(self):
        # All vertices clear the finger. Only the first edge of the middle
        # exposure needs to move, and its time residual is below threshold.
        frames = [exposure(i/30,[.4,0.,0.],[.2,0.,0.]) for i in range(3)]
        for f in frames:
            f["unresolved"] = [0.]
        frames[1]["L"][5:9] = [[.1,.003,z] for z in (-.03,-.01,.01,.03)]
        before = copy.deepcopy(frames)
        records = {1:(None,np.array([False,True,False]))}
        _refine_windows(frames,0,[.5]*3,records,Groove.for_division("1A"))
        self.assertEqual(frames[::2],before[::2])
        self.assertLess(positions(frames[1])[1,1],-.001)
        self.assertLessEqual(arc(positions(frames[1]))[-1],.5)

    def test_adaptive_measurement_resists_a_fast_jump_but_brackets_an_occlusion(self):
        frames = [exposure(i/30,[.4,0.,0.],[.2,y,0.]) for i,y in enumerate((.1,-.1,.1))]
        for f in frames:
            f["unresolved"] = [0.]
        free = np.array([False,True,False])
        records = {i:(lambda *args: None,free) for i in range(3)}
        groove = Groove.for_division("1A")
        with patch("copycat.physics.dynamics._solve_window") as solve:
            _refine_windows(frames,0,[.6]*3,records,groove)
            solve.assert_not_called()
            records[1] = None,free
            _refine_windows(frames,0,[.6]*3,records,groove)
            solve.assert_called_once()

    def test_overlapping_windows_improve_a_known_swing_over_the_two_sweeps(self):
        # A constant-speed change in sag with two adjacent bad estimates.
        u = np.arange(1,16)/16
        truth = np.linspace(.08,.14,7)
        frames = []
        for i,sag in enumerate(truth+[0,0,.10,-.09,0,0,0]):
            guides = np.column_stack((.4*u,-sag*np.sin(np.pi*u),np.zeros_like(u)))
            f = exposure(i/30,[.4,0.,0.],*guides.tolist())
            f["unresolved"] = [0.]
            frames.append(f)
        budgets = [.7]*len(frames)
        locks = {i:set() for i in range(len(frames))}
        groove = Groove.for_division("1A")
        seed = copy.deepcopy(frames)
        with patch("copycat.physics.dynamics._refine_windows"):
            settle(seed,0,budgets,locks,None,groove=groove)
        settle(frames,0,budgets,locks,None,groove=groove)
        def error(rows):
            return np.linalg.norm(truth+[positions(f)[8,1] for f in rows])
        self.assertLess(error(frames),error(seed))
        self.assertLess(rope_metrics(frames)["secondDifferenceMm"],rope_metrics(seed)["secondDifferenceMm"])
        for f,budget in zip(frames,budgets):
            self.assertLessEqual(arc(positions(f))[-1],budget+1e-6)
            np.testing.assert_array_equal(positions(f)[[0,-1]],[[0.,0.,0.],[.4,0.,0.]])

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
