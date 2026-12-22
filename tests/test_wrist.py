"""Ordered, sliding wrist contacts on a shared paired rig."""
import unittest

import numpy as np

from copycat.analysis.calibration import reconstruct_pair
from copycat.analysis.calibration_spec import CalibrationPlan, PairedPlan
from copycat.motion import RIG
from copycat.physics.armcord import WRIST_SEGMENTS, arm_gaps, wrist_arc
from copycat.physics.length import path_length


def project(division="2A"):
    data = dict(sha256="a"*64,division=division,name="转腕",fps=30.,pixelsPerMeter=400.,
                grips=[[0,50,80,170,80]],steps=[dict(startFrame=0,title="转腕",note="绳股绕过前臂")],
                elbows={"L":[[0,160,90,.4],[2,160,100,.5]]},handYaw={"R":[[0,15],[2,40]]})
    axle = dict(axis=[1,0,0],turns=[],evidence="两杯左右排列")
    if division=="1A":
        return dict(data,axle=axle,cordLength=.9,ball=[[40,120,.9]]*3,
                    depth=[dict(frame=0,shoulderYawDeg=0,rightZ=.3,leftZ=.4,ballZ=.4)],
                    routes=[dict(startFrame=0,nodes=["R10","Y0"])],
                    observations=[dict(frame=i,status="uncertain",lines=[]) for i in range(3)])
    tracks = [dict(ball=[[x,120,.9]]*3,axle=axle,cordLength=.9,
                   phases=[dict(endFrame=0,phase="normal",woundM=0.)],
                   routes=[dict(startFrame=0,nodes=[tie,f"Y{k}"],evidence="独立出线")])
              for k,(tie,x) in enumerate((("R10",40),("L10",200)))]
    tracks[0]["routes"][0]["nodes"].insert(1,"sleeve")
    tracks[0]["bodyWraps"] = dict(sleeve=dict(type="wrist",side="L",evidence="逆向滑过袖口",
                                              keys=[[0,.3,190,10],[2,.5,170,-10]]))
    return dict(data,tracks=tracks,depth=[[0,0.,.3,.4,.4,.5]])


class WristArc(unittest.TestCase):
    def test_signed_long_sweep_keeps_chords_clear_on_both_arms(self):
        body = np.zeros((17,3))
        for j,x in enumerate((.3,-.3)):
            body[7+j] = [x,0.,0.]
            body[9+j] = [x,0.,RIG["forearm"]]
        for i,side in enumerate("LR"):
            for turn in (270,-270,359,-359):
                with self.subTest(side=side,turn=turn):
                    points = wrist_arc(body,side,.4,0,turn)
                    self.assertEqual(len(points),WRIST_SEGMENTS+1)
                    np.testing.assert_allclose(points[:,2],.6*RIG["forearm"])
                    x,y,_ = (points-body[9+i]).T
                    angles = np.degrees(np.unwrap(np.arctan2(y,x)))
                    np.testing.assert_allclose(angles,np.linspace(0,turn,len(points)),atol=1e-8)
                    self.assertGreater(arm_gaps(body,points)[0][2*i+1].min(),0.)

    def test_vertical_or_missing_axis_cannot_define_entry(self):
        body = np.zeros((17,3))
        for y in (0.,RIG["forearm"]):
            body[9,1] = y
            with self.assertRaisesRegex(ValueError,"绕腕"):
                wrist_arc(body,"L",.2,0,90)

    def test_moving_wrap_survives_material_and_surface_solve(self):
        plan = PairedPlan(project())
        body = np.zeros((3,17,3))
        body[:,:7,1] = 1.
        body[:,9] = [0.,0.,.45]
        body[:,10] = [-.32,0.,.35]
        body[:,7:9] = body[:,9:11]-[0.,0.,RIG["forearm"]]
        hands = {}
        for i,side in enumerate("LR"):
            h = np.repeat(body[:,9+i,None,:],21,axis=1)
            h[:,1:,1] += .1
            if side=="R":
                h[:,9:13] = [[x,0.,.35] for x in (-.26,-.22,-.19,-.17)]
            else:
                h[:,9:13] = [[0.,y,.45] for y in (.085,.13,.155,.17)]
            hands[side] = h
        positions = [np.tile(point,(3,1)) for point in ([.23,0.,.35],[0.,.45,.54])]
        frames = reconstruct_pair(body,hands,np.arange(3)/30,plan,lambda p:p,positions)
        for i,f in enumerate(frames):
            path = f["strings"][0]
            self.assertEqual((path[0],path[-1]),("R10","Y0"))
            points = np.asarray(path[1:-1])
            expected = wrist_arc(body[i],"L",.3+.1*i,190-10*i,10-10*i)
            start = np.linalg.norm(points-expected[0],axis=1).argmin()
            np.testing.assert_allclose(points[start:start+len(expected)],expected,atol=1e-6)
            for k,route in enumerate(f["strings"]):
                self.assertAlmostEqual(path_length(f,route)+f["unresolved"][k]+f["wound"][k],
                                       plan["tracks"][k]["cordLength"],places=6)


class WristCalibration(unittest.TestCase):
    def test_arm_pose_tracks_share_the_observation_clock(self):
        for division,model in (("1A",CalibrationPlan),("2A",PairedPlan),("3A",PairedPlan)):
            src = project(division)
            self.assertEqual(model(src)["elbows"],src["elbows"])
            self.assertEqual(model(src)["handYaw"],src["handYaw"])
            for key,side in (("elbows","L"),("handYaw","R")):
                first,last = src[key][side]
                for rows in ([],[first,first],[last,first],[[3,*first[1:]]]):
                    with self.subTest(division=division,key=key,rows=rows),self.assertRaisesRegex(ValueError,key):
                        model(dict(src,**{key:{side:rows}}))

    def test_unwrapped_angles_and_consistent_signed_sweep(self):
        src = project()
        wrap = src["tracks"][0]["bodyWraps"]["sleeve"]
        wrap["keys"] = [[0,0.,340,390],[2,1.,370,420]]
        self.assertEqual(PairedPlan(src)["tracks"][0]["bodyWraps"]["sleeve"]["keys"],wrap["keys"])
        for rows in ([],[[0,-.1,0,90]],[[0,1.1,0,90]],[[3,.5,0,90]],[[0,.5,0,0]],
                     [[0,.5,10,370]],[[0,.5,10,-350]],[[0,.5,0,90],[1,.5,0,-90]],
                     [[1,.5,0,90],[1,.5,0,90]],[[2,.5,0,90],[1,.5,0,90]]):
            wrap["keys"] = rows
            with self.subTest(rows=rows),self.assertRaises(ValueError):
                PairedPlan(src)

    def test_interlock_index_counts_only_earlier_expanded_arcs(self):
        src = project()
        first,second = src["tracks"]
        first["routes"][0]["nodes"].insert(2,"fold")
        second["bodyWraps"] = dict(other=dict(first["bodyWraps"]["sleeve"],side="R"))
        second["routes"][0]["nodes"][1:1] = ["fold","other"]
        src["interlocks"] = [dict(name="fold",pixels=[[0,100,170],[2,120,180]],
                                  upperFront="L",evidence="共同折返点")]
        self.assertEqual(PairedPlan(src).interlocks,[[([2+WRIST_SEGMENTS,1],"L")]]*3)
        src["interlocks"][0]["name"] = "sleeve"
        first["routes"][0]["nodes"].remove("fold")
        second["routes"][0]["nodes"][1] = "sleeve"
        with self.assertRaisesRegex(ValueError,"同名"):
            PairedPlan(src)

    def test_local_guide_conflict_and_expanded_route_limit(self):
        src = project()
        track = src["tracks"][0]
        track["guides"] = {"sleeve":[[0,100,170]]}
        with self.assertRaisesRegex(ValueError,"同名"):
            PairedPlan(src)
        del track["guides"]
        track["routes"][0]["nodes"][1:2] = ["sleeve"]*(1+62//(WRIST_SEGMENTS+1))
        with self.assertRaisesRegex(ValueError,"64"):
            PairedPlan(src)
