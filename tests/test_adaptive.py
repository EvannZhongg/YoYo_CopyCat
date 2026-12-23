import copy
import unittest

import numpy as np

from copycat.analysis.analyze import counterweight_track
from copycat.analysis.calibration_spec import CalibrationPlan
from copycat.checks.straight import check_straight
from copycat.motion import Motion, MotionFile, motion_json, one_contact_change, reference
from copycat.physics.cord import Groove, constrain, fit_trace
from copycat.physics.dynamics import guide_rim
from copycat.physics.length import path_length, validate_options


def exposure(i, x=.4):
    right = [[2., 2., 2.]]*21
    right[9:13] = [[0.,y,0.] for y in (-.045,0.,.029,.05)]
    return dict(t=round(i/30,6), body=[[2., 2., 2.]]*17, L=[[2., 2., 2.]]*21, R=right,
                balls=[[x,0.,0.]], strings=[["R10","Y0"]], confidence=[1.], axes=[[0.,0.,1.]])


def plan(**updates):
    return CalibrationPlan(dict(
        sha256="a"*64, division="1A", fps=30, name="test", pixelsPerMeter=500, cordLength=1.,
        axle=dict(axis=[0,0,1], evidence="front", turns=[]),
        ball=[[200,200,1]]*2, grips=[[0,0,200,200,0]],
        observations=[dict(frame=i,status="partial",lines=[[[10,200],[190,200]]]) for i in range(2)],
        depth=[dict(frame=0, shoulderYawDeg=0, rightZ=0, leftZ=0, ballZ=0)],
        steps=[dict(startFrame=0,title="test",note="test")],
        routes=[dict(startFrame=0,nodes=["R10","Y0"])]) | updates)


class Adaptive(unittest.TestCase):
    def test_visible_straight_span_does_not_pay_for_missing_length(self):
        spec = plan()
        frames = [exposure(i) for i in range(2)]
        constrain(frames,"1A",spec)
        self.assertEqual(check_straight(frames,spec)["maxDeviationPx"],0.)
        for f in frames:
            self.assertEqual(f["unresolved"],[.6])
            self.assertEqual(f["wound"],[0.])
            self.assertEqual(f["balls"],[[.4,0.,0.]])

    def test_authored_straight_and_real_loop_share_a_cord(self):
        mark = dict(start=0,end=1,span=0,evidence="clearly straight")
        spec = plan(straightSpans=[mark], routes=[dict(startFrame=0,nodes=["R10","L7","bend","Y0"])],
                    guides={"bend":[[0,150,260]]})
        frames = [exposure(i) for i in range(2)]
        for f in frames:
            f["L"][5:9] = [[.2,0.,z] for z in (-.067,-.026,0.,.019)]
            f["strings"] = [["R10","L7",[.3,-.12,0.],"Y0"]]
        constrain(frames,"1A",spec)
        for f in frames:
            route = f["strings"][0]
            split = list(map(reference,route)).index("L7")
            self.assertAlmostEqual(path_length(f,route[:split+1]),.2,delta=.012)
            self.assertGreater(np.linalg.norm(np.asarray(route[split]["point"])-f["L"][7]),.010)
            self.assertGreater(path_length(f,route[split:]),.21)
        for change in [dict(end=2),dict(span=1),dict(evidence=" ")]:
            with self.assertRaises(ValueError):
                plan(straightSpans=[mark|change])

    def test_trace_preserves_measured_bend_below_limit(self):
        f = exposure(0)
        f["strings"][0].insert(1,[.2,.1,0.])
        fit_trace(f,0,["R10","tip","Y0"],1.,.001,groove=Groove.for_division("1A"),adaptive=True)
        self.assertEqual(f["strings"][0][1],[.2,.1,0.])

    def test_round_trip_and_phase_checks_are_on_material_not_image(self):
        frames = [exposure(i,x) for i,x in enumerate((.4,.5,.45))]
        constrain(frames,"1A",cord_lengths=[.7])
        clip = Motion(version="yoyo/4", name="test", division="1A", fps=30, duration=.1,
                      source="estimate", steps=[dict(t=0,title="test",note="test")], frames=frames)
        self.assertEqual(MotionFile.model_validate_json(motion_json(clip)).expanded,clip)
        for f in clip.frames:
            self.assertAlmostEqual(f.cord_length(0),.7,places=6)
            self.assertEqual(f.phase,["normal"])
        for value in (None,[],[.1,.2],[-.1],[.4]):
            raw = clip.model_dump()
            raw["frames"][1]["unresolved"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                Motion.model_validate(raw)
        raw = clip.model_dump()
        f = raw["frames"][1]
        f["wound"][0] += .01
        f["unresolved"][0] -= .01
        with self.assertRaisesRegex(ValueError,"常态"):
            Motion.model_validate(raw)

    def test_auto_and_manual_length_are_independent_for_each_cord(self):
        frames = [exposure(i) for i in range(3)]
        for f in frames:
            f["L"][9:13] = [[1.,0.,z] for z in (-.045,0.,.029,.05)]
            f["strings"].append(["L10","Y1"])
            f["axes"] *= 2
            f["balls"].append([1.,-.3,0.])
            f["confidence"].append(1.)
        for lengths,expected in [(None,[.4,.3]),([.7],[.7,.7]),([.65,.55],[.65,.55])]:
            solved = copy.deepcopy(frames)
            constrain(solved,"3A",cord_lengths=lengths)
            for f in solved:
                for j,route in enumerate(f["strings"]):
                    self.assertAlmostEqual(path_length(f,route)+f["unresolved"][j],expected[j],places=6)
        with self.assertRaisesRegex(ValueError,"超过绳长"):
            constrain(frames,"3A",cord_lengths=[.3,.4])
        for invalid in ([],[0.],[float("nan")],[float("inf")],[5.1],[1.,2.,3.]):
            with self.assertRaises(ValueError):
                validate_options("3A","adaptive",invalid)

    def test_dense_entry_does_not_fold_back_inside_rim(self):
        path = ["R10",None,None,None,"Y0"]
        free = np.array([False,True,True,True,False])
        p = np.array([[.08,0.,.1],[.018,0.,.03],[.01,0.,.02],[.005,0.,.01],[0.,0.,0.]])
        before = p.copy()
        guide_rim(p,path,free,[0.,0.,1.],.3,groove=Groove.for_division("1A"),adaptive=True)
        np.testing.assert_equal(before,p)

    def test_missing_weight_interpolates_between_measured_ends(self):
        measured = np.array([[.3,0.,.2],[0.,0.,0.],[.5,0.,.2]])
        fallback = np.zeros_like(measured)
        result = counterweight_track(measured,[.9,0.,.9],fallback,[0.,.03,.06])
        np.testing.assert_allclose(result[1],[.4,0.,.2])
        np.testing.assert_array_equal(result[[0,2]],measured[[0,2]])
        result = counterweight_track(measured,[.9,0.,.9],fallback,[0.,.5,1.])
        np.testing.assert_array_equal(result[1],fallback[1])

    def test_freehand_has_two_moving_ends_and_ordered_handoffs(self):
        frames = [exposure(i,.4+i*.005) for i in range(8)]
        for i,f in enumerate(frames):
            f.update(weight=[i*.005,0.,0.],weightConfidence=.9)
            f["R"][9:13] = [[.1,.05,z] for z in (0.,.045,.074,.095)]
            f["L"][5:9] = [[.3,.08,z] for z in (-.067,-.026,0.,.019)]
            f["strings"] = [["CW","R9","L7","Y0"] if i<4 else ["CW","Y0"]]
        constrain(frames,"5A",cord_lengths=[.65])
        paths = [f["strings"][0] for f in frames]
        refs = [[reference(k) for k in path if reference(k)] for path in paths]
        self.assertEqual(refs[0],["CW","R9","L7","Y0"])
        self.assertEqual(refs[-1],["CW","Y0"])
        self.assertTrue(all(one_contact_change(a,b) for a,b in zip(refs,refs[1:])))
        for i,f in enumerate(frames):
            self.assertEqual(f["weight"],[i*.005,0.,0.])
            self.assertAlmostEqual(path_length(f,paths[i])+f["unresolved"][0],.65,places=6)
