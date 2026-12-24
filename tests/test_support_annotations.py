"""Surface support annotations through authoring, edits and agent-facing views."""
import hashlib
import json
from math import dist
import unittest

import numpy as np

from copycat.analysis.calibration_spec import CalibrationPlan, compact_routes
from calibration_projects import single_track
from copycat.editing import inspect_frames, apply_edits, checked_patch, summary
from copycat.motion import CORD_RADIUS, RIG, Motion, MotionFile, motion_json
from copycat.physics.armcord import body_gaps
from copycat.physics.cord import anchor, arc
from copycat.physics.fingers import contact_timeline, finger_report
from copycat.physics.surface import register, solve_surfaces


def support(**edits):
    return dict(type="support", joint="L7", along=.25, side="front", layer=0, evidence="近镜头一侧") | edits


def route(frame, *nodes):
    return dict(startFrame=frame, nodes=["R10", *nodes, "Y0"])


def calibration(*routes):
    return single_track(dict(sha256="a"*64, division="1A", fps=30, name="test", pixelsPerMeter=500, cordLength=1.,
                axle=dict(axis=[0,0,1], evidence="front", turns=[]),
                ball=[[200,200,1]]*3, grips=[[0,0,200,200,0]],
                observations=[dict(frame=i,status="uncertain",lines=[]) for i in range(3)],
                depth=[dict(frame=0, shoulderYawDeg=0, rightZ=0, leftZ=0, ballZ=[0])],
                steps=[dict(startFrame=0,title="test",note="test")], routes=list(routes)))


class SupportAnnotations(unittest.TestCase):
    def test_registration_uses_available_length_to_clear_the_head(self):
        spec = CalibrationPlan(calibration(route(0,support())))
        body = np.tile([0.,-1.,0.],(17,1))
        body[3:5] = [.09,-RIG["headRadius"]-CORD_RADIUS+.001,0.]
        left,right = [[1.,1.,1.]]*21,[[-1.,1.,1.]]*21
        left[5:9] = [[.3,y,0.] for y in (-.065,-.025,0.,.02)]
        right[9:13] = [[0.,y,0.] for y in (-.045,0.,.029,.05)]
        f = dict(body=body.tolist(),L=left,R=right,balls=[[.55,0.,0.]],
                 strings=[["R10",[.04,0.,0.],[.14,0.,0.],"L7","Y0"]])
        guides = np.array(f["strings"][0][1:3])
        self.assertAlmostEqual(body_gaps(body,guides)[0].min(),-.001)
        budget = spec.ropes[0].budgets[0]
        register(f,0,spec.ropes[0].supports[0],{},budget,True,spec.ropes[0],0)
        path = f["strings"][0]
        points = np.array([anchor(f,k) for k in path])
        self.assertGreater(points[1:3,1].mean(),0.)
        self.assertGreaterEqual(body_gaps(body,points)[0].min(),0.)
        self.assertLess(arc(points)[-1],budget)
        self.assertFalse(finger_report(f)["penetrations"])
        self.assertEqual([k["joint"] for k in path if isinstance(k,dict)],["L7"])
        np.testing.assert_array_equal(f["body"],body)

    def test_visits_do_not_merge_and_release_is_free(self):
        spec = calibration(route(0, support(), "Y0", support(along=.75,side="back")),
                           route(1, "L7", "Y0", {"type":"releaseGuide", "anchor":"L7"}))
        for division in ("1A", "5A"):
            if division == "5A":
                spec.update(division="5A", weight=[[10,10,1]]*3)
                spec["depth"][0]["weightZ"] = 0.
                for row in spec["tracks"][0]["routes"]:
                    row["nodes"][0] = "CW"
            plan = CalibrationPlan(spec).ropes[0]
            self.assertEqual(plan.routes[0][1:], ["L7","Y0","L7","Y0"])
            self.assertEqual(plan.supports[0], [dict(joint="L7",along=.25,side="front",layer=0),
                                                dict(joint="L7",along=.75,side="back",layer=0)])
            self.assertEqual(plan.routes[1][1:], ["L7","Y0","~L7","Y0"])
            self.assertEqual(plan.supports[1], [dict(joint="L7",along=0,side="auto",layer=0)])
            self.assertEqual(plan.supports[1], plan.supports[2])

    def test_patch_and_compaction_preserve_slide_side_and_evidence(self):
        original = calibration(route(0,support()),route(1,support()),route(2,support(evidence="帧 2")))
        keys = compact_routes(CalibrationPlan(original)["tracks"][0]["routes"])
        self.assertEqual([i for i,_,_ in keys], [0,2])
        raw = json.dumps(original).encode()
        for edit in (dict(along=.5), dict(side="right"), dict(joint="L8",along=0)):
            changed = route(1, support(**edit))
            patch = dict(version="yoyo-patch/2",baseSha256=hashlib.sha256(raw).hexdigest(),
                         operations=[dict(op="setRoute",cord=0, **changed)])
            patch = checked_patch(hashlib.sha256(raw).hexdigest(),patch)
            updated = apply_edits(json.loads(raw), patch.operations)
            self.assertEqual(updated["tracks"][0]["routes"][1], changed)
            self.assertEqual(CalibrationPlan(updated).ropes[0].supports[1][0],
                             dict(joint="L7", along=.25, side="front", layer=0) | edit)

    def test_bad_supports_rejected_before_inference(self):
        missing = support()
        del missing["layer"]
        for bad in ("L0", "R0", support(joint="L0"), support(joint="R8"), support(joint="Y0"),
                    support(along=1.1), support(along=-.1), support(along=True),
                    missing, support(layer=-1), support(layer=True), support(layer=0.), support(layer="0"),
                    support(side="near"), support(evidence="  "), support(point=[0,0,0])):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                CalibrationPlan(calibration(route(0, bad)))
        for nodes in ([support(joint="R10"),"Y0"], ["R10",support()]):
            with self.assertRaises(ValueError):
                CalibrationPlan(calibration(dict(startFrame=0,nodes=nodes)))
        with self.assertRaisesRegex(ValueError,"接触顺序"):
            CalibrationPlan(calibration(route(0, support()), route(1, support(joint="L11"))))

    def test_stack_needs_contiguous_layers_at_a_single_station_and_side(self):
        for visits in ((support(layer=1),), (support(), support(layer=2)),
                       (support(), support(), support(layer=1)),
                       (support(), support(layer=1), support(layer=1)),
                       (support(), support(layer=1,along=.5)),
                       (support(), support(layer=1,side="back"))):
            with self.subTest(visits=visits), self.assertRaisesRegex(ValueError, "layer"):
                CalibrationPlan(calibration(route(0,*visits)))
        # A repeated visit on a different normal can remain directly on the skin.
        plan = CalibrationPlan(calibration(route(0, support(), "Y0", support()))).ropes[0]
        self.assertEqual([s["layer"] for s in plan.supports[0]], [0,0])

    def test_layer_is_part_of_contact_identity(self):
        outer = support(layer=1)
        first = route(0, outer, "Y0", support())
        with self.assertRaisesRegex(ValueError, "接触顺序"):
            CalibrationPlan(calibration(first, route(1, support(), "Y0", outer)))
        a = dict(route(0,outer,support()), ids=["tie","top","base","end"])
        b = dict(route(1,support()),ids=["tie","top","end"])
        with self.assertRaisesRegex(ValueError, "id"):
            CalibrationPlan(calibration(a,b))
        b["ids"][1] = "base"
        plan = CalibrationPlan(calibration(a,b)).ropes[0]
        self.assertEqual(plan.support_ids[:2], [["top","base"],["base"]])

    @staticmethod
    def solved(*routes):
        spec = CalibrationPlan(calibration(*routes))
        plan = spec.ropes[0]
        frames = []
        for i, path in enumerate(plan.routes):
            left = [[1.,1.,1.]]*21
            right = [[-1.,1.,1.]]*21
            left[5:9] = [[.2,y,0.] for y in (-.065,-.025,0.,.02)]
            right[9:13] = [[0.,y,0.] for y in (-.045,0.,.029,.05)]
            body = [[1.,1.,1.]]*17
            body[10] = right[0]
            frames.append(dict(L=left,R=right,body=body,balls=[[.4,0.,0.]],axes=[[0,0,1]],
                               t=i/30,strings=[path]))
        solve_surfaces(frames, 0, plan.budgets, calibration=spec.ropes[0])
        return Motion(version="yoyo/4",source="agent",division="1A",name="test",duration=.1,
                      fps=30,frames=frames,steps=[dict(t=0,title="test",note="test")])

    def test_outer_first_roundtrip_and_layer_geometry(self):
        clip = self.solved(route(0,support(layer=1),"Y0",support()))
        restored = MotionFile.model_validate_json(motion_json(clip)).expanded
        self.assertEqual(restored,clip)
        outer,base = [node for node in restored.frames[0].strings[0] if isinstance(node,dict)]
        self.assertEqual((outer["layer"],base["layer"]),(1,0))
        self.assertAlmostEqual(dist(outer["point"],base["point"]),2*CORD_RADIUS,delta=1e-6)
        report, = inspect_frames(clip,frames="0:0",fields="fingers")
        self.assertEqual([c["layer"] for c in report["fingers"]["contacts"][1:]],[1,0])
        frames = restored.model_dump()["frames"]
        for f in (frames[0],frames[-1]):
            f["strings"][0] = ["R10","Y0",base,"Y0"]
        events = contact_timeline(frames)["events"]
        self.assertEqual([(e["action"],e["layer"]) for e in events],[("pickup",1),("release",1)])

        # A held free tip still carries contact identity without a phase schedule.
        data = clip.model_dump()
        data["division"] = "4A"
        for f in data["frames"]:
            f["strings"][0] = ["R10",outer,"Y0",base]
        Motion.model_validate(data)
        data["frames"][1]["strings"][0] = ["R10",base,"Y0",outer]
        with self.assertRaisesRegex(ValueError, "接触顺序"):
            Motion.model_validate(data)

        # Both bad locations can pass the broad per-layer radius check.
        x,y,z = outer["point"]
        for bad in ((x,y,z-.00005),(x+.6*z,y,.8*z)):
            data = clip.model_dump()
            node = next(n for n in data["frames"][0]["strings"][0] if isinstance(n,dict))
            node["point"] = bad
            with self.subTest(point=bad), self.assertRaisesRegex(ValueError,"同一法线"):
                Motion.model_validate(data)

    def test_a_tilted_stack_can_have_correct_spacing_but_leave_the_section(self):
        clip = self.solved(route(0,support(layer=1),"Y0",support()))
        data = clip.model_dump()
        for node in data["frames"][0]["strings"][0]:
            if isinstance(node,dict):
                # Rotate both radii identically about X. Their lengths,
                # common direction and spacing still agree with each other.
                x,y,z = node["point"]
                node["point"] = (x,y+.1*z,.99**.5*z)
        with self.assertRaisesRegex(ValueError, "法线须垂直"):
            Motion.model_validate(data)

    def test_views_preserve_direction_and_expose_actual_contact(self):
        clip = self.solved(route(0, support()), route(2, support(along=.5)))
        report = summary(clip,geometry=True)
        self.assertEqual(report["issues"]["penetrationFrames"],[])
        first, second = report["segments"]
        self.assertEqual(first["orderedRefs"], [["R10","L7","Y0"]])
        self.assertEqual(first["endFrame"], 1)
        self.assertEqual(second["supports"], [[dict(joint="L7",along=.5,side="front",layer=0)]])
        row, = inspect_frames(clip,frames="2:2",fields="fingers")
        self.assertEqual(set(row), {"t","frame","fingers"})
        self.assertEqual(row["fingers"]["contacts"][1]["along"],.5)
        self.assertGreaterEqual(row["fingers"]["contacts"][1]["offsetMm"][2],10.05)
        self.assertFalse(row["fingers"]["penetrations"])

        # A motion carries the solved exterior point, even for an auto
        # observation. A bare finger label is legal only in calibration.
        payload = clip.model_dump()
        with self.assertRaises(ValueError):
            Motion.model_validate(dict(payload,version="yoyo/3"))
        path = payload["frames"][0]["strings"][0]
        slot = next(i for i,node in enumerate(path) if isinstance(node,dict))
        node = path[slot]
        for bad in ("L7", "R10", dict(node, point=clip.frames[0].L[7]),
                    {k:v for k,v in node.items() if k!="layer"},
                    dict(node,layer=0.), dict(node,layer=False), dict(node,layer=1),
                    dict(node,side="back"), dict(node,along=1.1)):
            path[slot] = bad
            with self.subTest(export=bad), self.assertRaises(ValueError):
                Motion.model_validate(payload)
