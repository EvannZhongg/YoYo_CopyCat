import json
import unittest

import numpy as np

from calibration_projects import single_plan
from copycat.checks.linecheck import check_frames, enforce
from copycat.checks.review import audit_supports, line_annotation, line_coverage
from copycat.checks.straight import check_straight, match_straight
from copycat.physics.cord import Groove
from copycat.physics.dynamics import settle


HORIZONTAL = [[0,100],[100,100]]
VERTICAL = [[100,100],[100,200]]


def plan(lines, hints=None, *, visible=False, route=("R10","L7","Y0"), division="1A", **geometry):
    row = dict(status="partial", lines=lines)
    if visible:
        row.update(status="visible", limit=2, masks=[])
    if hints is not None:
        row["lineHints"] = hints
    return single_plan(dict(
        division=division, name="sample", sha256="a"*64, fps=30, pixelsPerMeter=100,
        cordLength=3, ball=[[100,200,1]]*2, grips=[[0,0,100,100,100]],
        steps=[dict(startFrame=0,title="sample",note="sample")],
        depth=[dict(frame=0,shoulderYawDeg=0,rightZ=0,leftZ=0,ballZ=[0])],
        axle=dict(axis=[0,0,1],evidence="front",turns=[]),
        routes=[dict(startFrame=0,nodes=route)],
        observations=[dict(row,frame=i) for i in range(2)], **geometry))


def frame(*path):
    return dict(t=0.,R=[[0.,0.,0.]]*21,L=[[1.,0.,0.]]*21,
                balls=[[1.,-1.,0.]],axes=[[0.,0.,1.]],unresolved=[0.],
                strings=[list(path or ("R10","L7","Y0"))])


class LineEvidence(unittest.TestCase):
    def test_hints_require_alignment_legal_weights_and_current_spans(self):
        for hints in ([],[{},{}],[dict(weight=0)],[dict(weight=True)],[dict(weight=1.1)],
                      [dict(use="guess")],[dict(use="review",weight=.1)],[dict(span=0)],
                      [dict(span=2,evidence="missing")],[dict(span=.5,evidence="fraction")]):
            with self.subTest(hints=hints), self.assertRaises(ValueError):
                plan([HORIZONTAL],hints)

    def test_visible_holdout_cannot_lock_or_reject_but_review_still_fails(self):
        wrong = [[10,100],[10,180]]
        spec = plan([HORIZONTAL,wrong],[dict(use="review")]*2,visible=True)
        frames = [frame(),frame()]
        self.assertFalse(match_straight(frames[0],spec.ropes[0],0))
        enforce(frames,spec)
        row = check_frames(frames,spec)[0]
        self.assertFalse(row["passed"])
        self.assertGreater(row["extra"],row["limit"])
        self.assertEqual(row["lineEvidence"][0]["use"],"review")

    def test_mixed_visible_keeps_fit_tolerance_without_reverse_pull(self):
        frames = [frame(),frame()]
        wrong = [[10,100],[10,180]]
        hints = [dict(use="review"),{}]
        good = plan([wrong,HORIZONTAL],hints,visible=True)
        enforce(frames,good)
        self.assertFalse(check_frames(frames,good)[0]["passed"])
        with self.assertRaisesRegex(ValueError,"第 0 帧线位超限，标线 1"):
            enforce(frames,plan([HORIZONTAL,wrong],hints,visible=True))

    def test_named_span_catches_the_wrong_strand_and_rejects_stale_topology(self):
        hints = [dict(use="review",span=1,evidence="target second leg"),{}]
        spec = plan([HORIZONTAL,VERTICAL],hints,visible=True)
        rows = check_frames([frame(),frame("R10","Y0")],spec)
        self.assertEqual([r["passed"] for r in rows],[False,False])
        self.assertEqual(rows[0]["extra"],0)
        evidence = rows[0]["lineEvidence"][0]
        self.assertEqual((evidence["pathErrorPx"],evidence["spanErrorPx"]),(0,100))
        self.assertEqual(rows[1]["lineEvidence"][0]["reason"],"routeMismatch")
        self.assertEqual(line_coverage(rows)["reviewOnly"], dict(lines=2,frames=2,checked=1,failed=1))
        json.dumps(rows,allow_nan=False)

    def test_player_without_visit_indices_does_not_certify_span_assignment(self):
        hints = [dict(use="review",span=1,evidence="second leg"),{}]
        spec = plan([HORIZONTAL,VERTICAL],hints,visible=True)
        row = dict(cord=0,between=[0,0],fraction=0.)
        line_annotation(spec)(row,np.array([[0.,0.,0.],[1.,0.,0.],[1.,-1.,0.]]),[1.,-1.,0.])
        self.assertTrue(row["pathPassed"])
        self.assertIsNone(row["passed"])
        self.assertEqual(row["reason"],"spanUnavailable")

    def test_free_tip_is_a_span_boundary_even_while_the_ball_is_airborne(self):
        hint = dict(span=0,evidence="horizontal strand")
        spec = plan([HORIZONTAL],[hint],division="4A",visible=True,route=["R10","FREE"],
                    guides={"FREE":[[0,100,100]]})
        f = frame("R10",[.5,0.,0.],[1.,0.,0.])
        row = check_frames([f,f],spec)[0]
        self.assertTrue(row["passed"])
        self.assertEqual(row["lineEvidence"][0]["spanErrorPx"],0)
        self.assertEqual(set(match_straight(f,spec.ropes[0],0)),{0})
        span, = check_straight([f],spec)["review"]
        self.assertEqual((span["from"],span["to"],span["reason"]),("R10","FREE","matched"))
        self.assertEqual(audit_supports([f,f],spec.ropes[0],0),[])
        stale = frame("R10","L7")
        self.assertFalse(check_frames([f,stale],spec)[1]["passed"])
        self.assertEqual(audit_supports([f,stale],spec.ropes[0],0)[0]["frame"],1)

    def test_offstring_player_projects_from_moving_ball_instead_of_held_tip(self):
        spec = plan([HORIZONTAL],division="4A",visible=True,route=["R10","L7"],paired=[[0,1]])
        spec.ropes[0]["ball"][1] = [140,160,1]
        row = dict(cord=0,between=[0,1],fraction=.5)
        line_annotation(spec)(row,np.array([[0.,0.,0.],[1.,0.,0.]]),[1.2,-.8,.1])
        self.assertTrue(row["passed"])
        self.assertEqual(row["pixels"],HORIZONTAL)

    def test_free_flight_does_not_pull_a_marked_strand_with_the_ball(self):
        def solve(dy):
            spec = plan([[[20,90],[80,90]]],division="4A",route=["R10","L7"])
            spec.ropes[0]["ball"][0][1] -= 100*dy
            f = frame("R10",[.5,0.,0.],"L7")
            f["balls"][0][1] += dy
            settle([f],0,[3.],{0:set()},spec.ropes[0],groove=Groove.for_division(spec["division"]))
            return f["strings"][0][1][1]
        self.assertGreater(solve(0.),.01)
        self.assertAlmostEqual(solve(0.),solve(.5))

    def test_repeated_visits_disambiguated_only_by_confirmed_line(self):
        route = ["R10","Y0","L7","Y0"]
        def locked(hint):
            return set(match_straight(frame(*route),plan([VERTICAL],[hint],route=route).ropes[0],0))
        second = dict(span=2,evidence="return leg")
        self.assertEqual(locked({}),set())
        self.assertEqual(locked(second),{2})
        self.assertEqual(locked(dict(second,weight=.3)),set())
        self.assertEqual(locked(dict(second,use="review")),set())

    def test_soft_fit_pulls_only_the_identified_leg_at_the_requested_weight(self):
        def solve(hint):
            # Both projected legs coincide. The observed ridge is 10 px higher.
            f = frame("R10",[.5,0.,0.],"L7",[.5,0.,0.],"Y0")
            f["balls"][0] = [0.,0.,0.]
            spec = plan([[[120,190],[180,190]]],[hint])
            settle([f],0,[3.],{0:set()},spec.ropes[0],groove=Groove.for_division(spec["division"]))
            return [f["strings"][0][j][1] for j in (1,3)]
        leg = dict(span=1,evidence="return")
        self.assertEqual(solve(dict(leg,use="review")),[0.,0.])
        first,second = solve(leg)
        self.assertAlmostEqual(first,0.)
        self.assertGreater(second,.01)
        self.assertLess(solve(dict(leg,weight=.05))[1],second)
