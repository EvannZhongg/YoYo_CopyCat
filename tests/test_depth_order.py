import unittest

import numpy as np

from copycat.analysis.calibration import reconstructed
from copycat.analysis.calibration_spec import CalibrationPlan
from copycat.physics.collision import check_depth_order, resolve_depth
from copycat.physics.reach import fit_depth


def order(key, side, **changes):
    return dict(start=0, end=2, relativeTo=key, side=side, evidence="球与握点的遮挡次序") | changes


def plan(*orders, root="R10", **options):
    depth = dict(frame=0, shoulderYawDeg=0, rightZ=.35, leftZ=.4, ballZ=.28)
    data = dict(division="1A", name="depth", sha256="a"*64, fps=30, pixelsPerMeter=500,
                cordLength=1., ball=[[160,350,1]]*3, grips=[[0,175,100,360,100]],
                steps=[dict(startFrame=0,title="test",note="test")], depth=[depth],
                axle=dict(axis=[0,0,1],evidence="front",turns=[]),
                routes=[dict(startFrame=0,nodes=[root,"Y0"])],
                observations=[dict(frame=i,status="uncertain",lines=[]) for i in range(3)])
    if root == "CW":
        data.update(division="5A",weight=[[300,350,1]]*3)
        depth["weightZ"] = .4
    if orders:
        data["depthOrder"] = orders
    return CalibrationPlan(data | options)


def poses(z=.45):
    return [dict(body=np.zeros((17,3)),L=np.tile([-.1,0.,.4],(21,1)),
                 R=np.tile([.1,0.,.35],(21,1)),balls=[[.3,0.,z]],
                 strings=[["R10","Y0"]]) for _ in range(3)]


class DepthOrderTests(unittest.TestCase):
    def test_require_evidence_valid_range_and_available_reference(self):
        mark = order("L","front")
        for edit in [dict(start=2,end=1),dict(end=3),dict(start=-1),dict(evidence=" "),
                     dict(minGapMm=0),dict(side="left"),dict(relativeTo="CW"),dict(relativeTo="L7")]:
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                plan(mark | edit)
        with self.assertRaisesRegex(ValueError,"第 1 帧.*重叠"):
            plan(order("R","back",end=1),order("R","front",start=1))

    def test_grip_index_follows_attachment_and_bounds_are_inclusive(self):
        for root in ("L10","R10"):
            frames = poses()
            for f in frames:
                f[root[0]][10,2] = .38
            other = "R" if root=="L10" else "L"
            spec = plan(order(root[0],"front",start=1,minGapMm=2.345),
                        order(other,"back",start=1,minGapMm=10),root=root)
            for f in frames:
                f[other][7,2] = .41
            (lo,hi), = resolve_depth(frames,spec)
            np.testing.assert_allclose(lo,[.155,.38235,.38235])
            np.testing.assert_allclose(hi,[1.1,.4,.4])
            check_depth_order(frames,spec)
            frames[2][root[0]][10,2] = .45
            with self.assertRaisesRegex(ValueError,"第 2 帧.*depthOrder"):
                check_depth_order(frames,spec)

    def test_intersection_with_capsules_other_grip_and_cord_reach(self):
        frames = poses()
        with self.assertRaisesRegex(ValueError,"第 0 帧.*depthOrder"):
            resolve_depth(frames,plan(order("L","front"),order("R","back")))
        for f in frames:
            f["L"][7,0] = .3
        with self.assertRaisesRegex(ValueError,"第 0 帧.*depthOrder"):
            resolve_depth(frames,plan(order("L","front"),behind=[[0,2,"L"]]))
        for gap in (20,50):
            spec = plan(order("R","front",minGapMm=gap),cordLength=.205)
            frames = poses()
            bounds, = resolve_depth(frames,spec)
            if gap == 50:
                with self.assertRaisesRegex(ValueError,"第 0 帧球深度与绳长"):
                    fit_depth(frames,spec,bounds)
            else:
                fit_depth(frames,spec,bounds)
                check_depth_order(frames,spec)
                self.assertLess(frames[0]["balls"][0][2],.4)

    def test_counterweight_order_guides_swept_crossing(self):
        for side,sign in [("back",-1),("front",1)]:
            frames = poses(.4-sign*.01)
            for f,x in zip(frames,[-.12,.12,.13]):
                # Cross away from the hands so either sweep side is feasible.
                f.update(weight=[-x,-.3,.4],balls=[[x,-.3,.4-sign*.01]])
            spec = plan(order("CW",side,end=0),root="CW")
            resolve_depth(frames,spec)
            check_depth_order(frames,spec)
            for f in frames[:2]:
                self.assertGreater(sign*(f["balls"][0][2]-.4),.04)
                self.assertEqual(f["weight"][2],.4)
            self.assertAlmostEqual(frames[2]["balls"][0][2],.4-sign*.01)

    def test_weighted_cord_respects_arm_occlusion_between_exposures(self):
        for rear in (False, True):
            z = .39 if rear else .41
            frames = poses(z)
            for f,x in zip(frames,[-.42,-.18,-.16]):
                f["L"][:,0] = -.3
                f.update(weight=[.4,-.3,.4],balls=[[x,0.,z]])
            spec = plan(root="CW",behind=[[0,2,"L"]] if rear else [])
            (lo,hi), = resolve_depth(frames,spec)
            # Endpoints miss the hand. Only the interpolation crosses it.
            if rear:
                self.assertTrue((hi[:2] < .35).all())
            else:
                self.assertTrue((lo[:2] > .45).all())
            self.assertEqual(frames[2]["balls"][0][2],z)

    def test_swept_collision_blocks_layer_change_at_same_xy(self):
        frames = poses(.4)
        for f in frames:
            f["weight"] = [.3,0.,.4]
        spec = plan(order("CW","front",end=0),order("CW","back",start=1),root="CW")
        with self.assertRaisesRegex(ValueError,"扫掠冲突.*depthOrder"):
            resolve_depth(frames,spec)

    def test_weight_and_free_grip_orders_share_the_depth_window(self):
        frames = poses(.47)
        for f in frames:
            f["weight"] = [-.2,0.,.47]
            f["R"][7,2] = .56
        spec = plan(order("CW","front",minGapMm=80),order("R","back"),root="CW")
        resolve_depth(frames,spec)
        self.assertEqual(frames[0]["balls"][0][2],.55)
        self.assertEqual(frames[0]["weight"],[-.2,0.,.47])
        with self.assertRaisesRegex(ValueError,"第 0 帧.*depthOrder"):
            resolve_depth(frames,plan(order("CW","back"),root="CW"))

    def test_reconstruction_uses_order_and_empty_list_is_neutral(self):
        points = np.zeros((3,133,2))
        points[:,5,0],points[:,6,0] = 350,150
        def solve(spec):
            return reconstructed(points,np.zeros((3,133)),np.arange(3)/30,spec)[0]
        original = solve(plan())
        self.assertEqual(original,solve(plan(depthOrder=[])))
        self.assertLess(original[0]["balls"][0][2],original[0]["R"][10][2])
        marked = solve(plan(order("R","front",minGapMm=20)))
        for f,baseline in zip(marked,original):
            self.assertGreaterEqual(f["balls"][0][2]-f["R"][10][2],.02-1e-9)
            self.assertEqual(f["balls"][0][:2],baseline["balls"][0][:2])
