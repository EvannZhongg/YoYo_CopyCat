import unittest

import numpy as np

from copycat.analysis.calibration import reconstructed
from copycat.analysis.project import compile_calibration
from copycat.checks.ballcheck import audit_ball, surface_samples
from copycat.physics.armcord import forearm_lower_gaps, hand_lower_gaps, thigh_arc
from copycat.physics.cord import arc
from copycat.physics.torso import arm_torso_gap
from copycat.motion import CORD_RADIUS, MotionFile, RIG, ROOT


class OffstringCalibration(unittest.TestCase):
    def test_ryan_leg_pass_does_not_switch_sides_between_draws(self):
        path = ROOT / "resources" / "examples" / "4A.json"
        clip = MotionFile.model_validate_json(path.read_bytes()).expanded
        # Include the slack loop, knee catches, both turns and the waist pass.
        # Inspect either side of each contact change, including free flight.
        frames = clip.model_dump()["frames"]
        for start,stop in ((95,141),(165,175),(180,196),(247,263),
                           (266,292),(295,331),(385,397)):
            with self.subTest(start=start):
                drawn = audit_ball(frames[start:stop],clip.division,steps=16)
                self.assertGreater(drawn["minSurfaceLowerBodyClearanceMm"],0)
                self.assertEqual(drawn["lowerBodySweepReview"],[])

    def test_ryan_keeps_left_grip_and_slack_behind_the_turning_leg(self):
        path = ROOT / "resources" / "examples" / "4A.json"
        clip = MotionFile.model_validate_json(path.read_bytes()).expanded
        frames = clip.model_dump()["frames"][105:130]
        # The axle releases, but the left hand keeps the end throughout.
        for f in frames:
            self.assertEqual(f["strings"][0][-1]["joint"],"L7")
        # Include 3.61, 3.67, 3.68, 3.77, 3.86 and 4.14 s between source frames.
        for i,j,t,drawn in surface_samples(frames,clip.division,10,0):
            u = drawn["u"]
            def pose(key):
                return (1-u)*np.asarray(frames[i][key])+u*np.asarray(frames[j][key])
            p = np.asarray(drawn["surface"])
            self.assertGreater(arc(p)[-1],1.,t)
            self.assertLess(np.linalg.norm(p[-1]-pose("L")[7]),.015,t)
            # Follow the anatomical back of the thigh through the turn.
            # A camera-depth comparison changes sign as the leg rotates.
            wrap = thigh_arc(pose("body"),"R","R",.5)
            distance = np.linalg.norm(p-wrap[len(wrap)//2],axis=1)
            self.assertLess(distance.min(),min(RIG["thighRadii"]),t)

    def test_ryan_reaches_under_left_leg_to_catch_tip(self):
        path = ROOT / "resources" / "examples" / "4A.json"
        frames = MotionFile.model_validate_json(path.read_bytes()).expanded.frames
        # Facing the camera, L7 travels from outside the raised knee to
        # its inner side, catches the falling tip, then draws it back out.
        def offset(f):
            return f.L[7][0]-f.body[13][0]
        self.assertGreater(offset(frames[181]),0)
        self.assertGreater(offset(frames[191]),0)
        # The ball descends between the grips in depth. Linear playback
        # preserves the ordering when both endpoints of a step satisfy it.
        for f in frames[180:192]:
            self.assertLess(f.L[7][2],f.balls[0][2])
            self.assertLess(f.balls[0][2],f.R[10][2])
        for f in frames[185:189]:
            self.assertLess(offset(f),0)
            self.assertEqual(f.strings[0][-1]["joint"],"L7")
        for a,b in zip(frames[180:193],frames[181:194]):
            for u in np.linspace(0,1,11):
                body = (1-u)*np.asarray(a.body)+u*np.asarray(b.body)
                hand = (1-u)*np.asarray(a.L)+u*np.asarray(b.L)
                self.assertGreater(hand_lower_gaps(body,hand,side="L").min(),0)
                self.assertGreater(forearm_lower_gaps(body,"L").min(),0)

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
        tip = dict(type="support", joint="L7", along=.5, side="auto", layer=0, evidence="绳从指尖引出")
        plan = self.plan([["R10","FREE"], ["R10",tip], ["R10","Y0",tip],
                          ["R10","Y0","FREE"], ["R10","FREE"]])
        self.assertEqual(plan.rope.routes[2], ["R10","Y0","L7"])
        self.assertEqual(plan.rope.supports[1], [dict(joint="L7", along=.5, side="auto", layer=0)])
        self.assertEqual(plan.rope.supports[3], [])
        self.assertEqual(plan.rope.tags, ["normal"]*5)
        np.testing.assert_allclose(plan.rope.wound, 0)

    def test_tip_depth_survives_axle_release_only_where_marked(self):
        paths = [["R10","Y0","FREE"],["R10","FREE"],["R10","FREE"]]
        plan = self.plan(paths,guideDepthMm=[[1,{"FREE":-75}]])
        points = np.zeros((3,133,2))
        points[:,5:11] = [[110,0],[0,0],[140,45],[-30,45],[100,80],[10,20]]
        points[:,11:13] = [[85,140],[25,140]]
        frames,_ = reconstructed(points,np.ones(points.shape[:2]),np.arange(3)/30,plan)
        for i,f in enumerate(frames):
            tip = f["strings"][0][-1]
            expected = f["R"][10][2] if i==2 else f["balls"][0][2]-(.075 if i else 0)
            self.assertAlmostEqual(tip[2],expected,places=5)
        with self.assertRaisesRegex(ValueError,"guideDepthMm"):
            self.plan([["R10","L7"]]*2,guideDepthMm=[[1,{"FREE":0}]])
        with self.assertRaisesRegex(ValueError,"实测绳路"):
            self.plan([["R10","bend","FREE"]]*2,guides={"FREE":[[0,120,180]],"bend":[[0,80,160]]},
                      guideDepthMm=[[1,{"bend":22}]])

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
