"""Surface support annotations through authoring, edits and agent-facing views."""
import hashlib
import json
import unittest

from copycat.analysis.calibration_spec import CalibrationPlan, compact_routes
from copycat.editing import inspect_frames, apply_edits, checked_patch, summary
from copycat.motion import Motion
from copycat.physics.surface import solve_surfaces


def support(**edits):
    return dict(type="support", joint="L7", along=.25, side="front", evidence="近镜头一侧") | edits


def route(frame, *nodes):
    return dict(startFrame=frame, nodes=["R10", *nodes, "Y0"])


def calibration(*routes):
    return dict(sha256="a"*64, division="1A", fps=30, name="test", pixelsPerMeter=500, cordLength=1.,
                axle=dict(axis=[0,0,1], evidence="front", turns=[]),
                ball=[[200,200,1]]*3, grips=[[0,0,200,200,0]],
                observations=[dict(frame=i,status="uncertain",lines=[]) for i in range(3)],
                depth=[dict(frame=0, shoulderYawDeg=0, rightZ=0, leftZ=0, ballZ=0)],
                steps=[dict(startFrame=0,title="test",note="test")], routes=list(routes))


class SupportAnnotations(unittest.TestCase):
    def test_visits_do_not_merge_and_release_is_free(self):
        spec = calibration(route(0, support(), "Y0", support(along=.75,side="back")),
                           route(1, "L7", "Y0", {"type":"releaseGuide", "anchor":"L7"}))
        for division in ("1A", "5A"):
            if division == "5A":
                spec.update(division="5A", weight=[[10,10,1]]*3)
                spec["depth"][0]["weightZ"] = 0.
                for row in spec["routes"]:
                    row["nodes"][0] = "CW"
            plan = CalibrationPlan(spec).rope
            self.assertEqual(plan.routes[0][1:], ["L7","Y0","L7","Y0"])
            self.assertEqual(plan.supports[0], [dict(joint="L7",along=.25,side="front"),
                                                dict(joint="L7",along=.75,side="back")])
            self.assertEqual(plan.routes[1][1:], ["L7","Y0","~L7","Y0"])
            self.assertEqual(plan.supports[1], [dict(joint="L7",along=0,side="auto")])
            self.assertEqual(plan.supports[1], plan.supports[2])

    def test_patch_and_compaction_preserve_slide_side_and_evidence(self):
        original = calibration(route(0,support()),route(1,support()),route(2,support(evidence="帧 2")))
        keys = compact_routes(CalibrationPlan(original)["routes"])
        self.assertEqual([i for i,_,_ in keys], [0,2])
        raw = json.dumps(original).encode()
        for edit in (dict(along=.5), dict(side="right"), dict(joint="L8",along=0)):
            changed = route(1, support(**edit))
            patch = dict(version="yoyo-patch/1",baseSha256=hashlib.sha256(raw).hexdigest(),
                         operations=[dict(op="setRoute", **changed)])
            patch = checked_patch(hashlib.sha256(raw).hexdigest(),patch)
            updated = apply_edits(json.loads(raw), patch.operations)
            self.assertEqual(updated["routes"][1], changed)
            self.assertEqual(CalibrationPlan(updated).rope.supports[1][0],
                             dict(joint="L7", along=.25, side="front") | edit)

    def test_bad_supports_rejected_before_inference(self):
        for bad in ("L0", "R0", support(joint="L0"), support(joint="R8"), support(joint="Y0"),
                    support(along=1.1), support(along=-.1), support(along=True),
                    support(side="near"), support(evidence="  "), support(point=[0,0,0])):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                CalibrationPlan(calibration(route(0, bad)))
        for nodes in ([support(joint="R10"),"Y0"], ["R10",support()]):
            with self.assertRaises(ValueError):
                CalibrationPlan(calibration(dict(startFrame=0,nodes=nodes)))
        with self.assertRaisesRegex(ValueError,"接触顺序"):
            CalibrationPlan(calibration(route(0, support()), route(1, support(joint="L11"))))

    def test_views_preserve_direction_and_expose_actual_contact(self):
        spec = CalibrationPlan(calibration(route(0, support()), route(2, support(along=.5))))
        plan = spec.rope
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
        solve_surfaces(frames, 0, plan.budgets, calibration=spec)
        clip = Motion(version="yoyo/3",source="agent",division="1A",name="test",duration=.1,
                      fps=30,frames=frames,steps=[dict(t=0,title="test",note="test")])
        report = summary(clip,geometry=True)
        self.assertEqual(report["issues"]["penetrationFrames"],[])
        first, second = report["segments"]
        self.assertEqual(first["orderedRefs"], [["R10","L7","Y0"]])
        self.assertEqual(first["endFrame"], 1)
        self.assertEqual(second["supports"], [[dict(joint="L7",along=.5,side="front")]])
        row, = inspect_frames(clip,frames="2:2",fields="fingers")
        self.assertEqual(set(row), {"t","frame","fingers"})
        self.assertEqual(row["fingers"]["contacts"][1]["along"],.5)
        self.assertGreaterEqual(row["fingers"]["contacts"][1]["offsetMm"][2],10.05)
        self.assertFalse(row["fingers"]["penetrations"])

        # A motion carries the solved exterior point, even for an auto
        # observation. A bare finger label is legal only in calibration.
        payload = clip.model_dump()
        with self.assertRaises(ValueError):
            Motion.model_validate(dict(payload,version="yoyo/2"))
        path = payload["frames"][0]["strings"][0]
        slot = next(i for i,node in enumerate(path) if isinstance(node,dict))
        node = path[slot]
        for bad in ("L7", "R10", dict(node, point=frames[0]["L"][7]),
                    dict(node,side="back"), dict(node,along=1.1)):
            path[slot] = bad
            with self.subTest(export=bad), self.assertRaises(ValueError):
                Motion.model_validate(payload)
