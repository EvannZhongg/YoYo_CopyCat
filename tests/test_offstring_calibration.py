import unittest

import numpy as np

from copycat.analysis.project import compile_calibration
from copycat.physics.armcord import thigh_arc
from copycat.physics.torso import arm_torso_gap
from copycat.motion import CORD_RADIUS, MotionFile, RIG, ROOT


class OffstringCalibration(unittest.TestCase):
    def test_ryan_arm_clearance_including_turns(self):
        path = ROOT / "resources" / "examples" / "4A.json"
        clip = MotionFile.model_validate_json(path.read_bytes())
        poses = np.array([frame.body for frame in clip.frames])
        # Include the right arm at 4.56 s (136.8) and left arm at 13.44 s
        # (403.2), as well as every source frame and both ends of the clip.
        for t in np.linspace(0,1,11):
            body = (1-t)*poses[:-1]+t*poses[1:]
            for side in "LR":
                gap = arm_torso_gap(body,side)
                self.assertTrue(np.isfinite(gap).all())
                self.assertGreater(gap.min(),0,(side,gap.argmin()+t))

    def plan(self, paths, **options):
        ledger = dict(sha256="a"*64, fps=30, observations=[
            dict(frame=i, status="uncertain", lines={}, ball=[120,140,.8])
            for i in range(len(paths))])
        marks = dict(division="4A", name="离绳试算", observationsSha256="b"*64,
                     cases={"free":dict(evidence="对照球槽进出")}, grips=[[0,10,20,100,80]],
                     depth=[dict(frame=0, shoulderYawDeg=0, rightZ=.2, leftZ=.2, ballZ=.3)],
                     steps=[dict(startFrame=0, title="抛球", note="托指保持绳尾")],
                     axle=dict(axis=[0,0,1], turns=[], evidence="正面圆杯"),
                     guides={"FREE":[[0,120,180]]},
                     routes=[dict(startFrame=i, nodes=path) for i,path in enumerate(paths)])
        return compile_calibration(ledger, marks | options, dict(pixelsPerMeter=300, cordLength=1.))[2]

    def test_flight_catch_and_release(self):
        tip = dict(type="support", joint="L7", along=.5, side="auto", evidence="绳从指尖引出")
        plan = self.plan([["R10","FREE"], ["R10",tip], ["R10","Y0",tip],
                          ["R10","Y0","FREE"], ["R10","FREE"]])
        self.assertEqual(plan.rope.routes[2], ["R10","Y0","L7"])
        self.assertEqual(plan.rope.supports[1], [dict(joint="L7", along=.5, side="auto")])
        self.assertEqual(plan.rope.supports[3], [])
        self.assertEqual(plan.rope.tags, ["normal"]*5)
        np.testing.assert_allclose(plan.rope.wound, 0)

    def test_endpoint_and_topology_errors(self):
        for paths, kwargs in [
            ([["R10","FREE"]]*2, dict(guides={})),
            ([["R10","Y0"]]*2, {}),
            ([["R10","FREE","L7"]]*2, {}),
            ([["R10","FREE"], ["R10","Y0","L7"]], {}),
            ([["R10","Y0","L7"], ["R10","FREE"]], {}),
            ([["R10","FREE"]]*2, dict(division="1A")),
        ]:
            with self.subTest(paths=paths, kwargs=kwargs), self.assertRaises(ValueError):
                self.plan(paths, **kwargs)

    def test_lift_track_and_thigh_wrap(self):
        paths = [["R10","under","L7"]]*2
        marks = dict(bodyWraps={"under":dict(type="thigh", side="R", entry="R", along=.6,
                                             evidence="膝下两侧可见折角")})
        lift = dict(keys=[[0,1,0,90,5],[1,1,0,90,0]], evidence="膝部与髋部等高")
        self.plan(paths, legLifts={"R":lift}, **marks)
        lift["keys"][1][0] = 2
        with self.assertRaisesRegex(ValueError, "legLifts"):
            self.plan(paths, legLifts={"R":lift}, **marks)
        body = np.zeros((17,3))
        body[14,2] = .45
        arc = thigh_arc(body,"R","R",.6)
        np.testing.assert_allclose(arc,thigh_arc(body,"R","L",.6)[::-1],atol=1e-8)
        np.testing.assert_allclose(arc[:,2],.27)
        self.assertLess(arc[0,0],0)
        self.assertLess(arc[len(arc)//2,1],0)
        mid = (arc[1:,:2]+arc[:-1,:2])/2
        self.assertGreater(np.linalg.norm(mid,axis=1).min(),np.interp(.6,[0,1],RIG["thighRadii"])+CORD_RADIUS)
