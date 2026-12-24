"""Shared clock and pose with independent tied material tracks."""
import hashlib
from copycat.analysis.project import resolve, sources
from contextlib import nullcontext
import json
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from copycat.analysis.calibration import lookup, reconstruct_cords
from copycat.analysis.calibration_spec import CalibrationPlan
from copycat.analysis.sampling import SamplingPlan
from copycat.assets import digest
from copycat.checks.diagnostics import cord_pair
from copycat.checks.review import compare, compare_reports
from copycat.physics.collision import ball_radius, check_depth_order, resolve_depth
from copycat.physics.cord import constrain, interlock
from copycat.physics.fingers import closest_pairs, sampled_penetrations
from copycat.physics.length import path_length
from copycat.motion import CORD_RADIUS, GEOMETRY, ROOT, Motion, MotionFile, motion_json
from copycat.playback import sample
from motion_fixtures import opening_motion


def marks():
    tracks = []
    for k, tie in enumerate(("R10", "L10")):
        tracks.append(dict(ball=[[k,1,.9],[k,2,0.],[k,3,.8]],
                           axle=dict(axis=[k,0,1], turns=[], evidence="第 2 帧露出杯口"),
                           cordLength=.85+.1*k,
                           phases=[dict(endFrame=0, phase="normal", woundM=.1*k),
                                   dict(endFrame=2, phase="throw" if k else "normal", woundM=0.)],
                           routes=[dict(startFrame=0, nodes=[tie,f"Y{k}"], evidence="直连")]))
    return dict(sha256="a"*64, division="3A", name="双球", fps=30., pixelsPerMeter=400.,
                tracks=tracks, grips=[[0,50,80,170,80]], depth=[dict(frame=0,shoulderYawDeg=0,rightZ=.3,leftZ=.3,ballZ=[.4,.45])],
                observations=[dict(frame=i,status="uncertain",lines=[]) for i in range(3)],
                steps=[dict(startFrame=0,title="放绳",note="第二颗先出")])


def pass_frames(xs):
    return [dict(body=[[0.,1.,0.]]*17,L=[[1.,1.,0.]]*21,R=[[-1.,1.,0.]]*21,
                 balls=[[x,0.,.41],[-x,0.,.42]]) for x in xs]


def project_files(src):
    data = json.loads(json.dumps(src))
    rows = data.pop("observations")
    ledger = dict(sha256=data.pop("sha256"),fps=data.pop("fps"),observations=[dict(r,lines={}) for r in rows])
    raw = json.dumps(ledger).encode()
    data.update(version="yoyo-calibration/2",observationsSha256=hashlib.sha256(raw).hexdigest(),
                cases=dict(main=dict(evidence="双球",crossMounts=data.pop("crossMounts",[]))))
    rules = dict(pixelsPerMeter=data.pop("pixelsPerMeter"),tracks=[])
    for track in data["tracks"]:
        rules["tracks"].append(dict(cordLength=track.pop("cordLength")))
        track["ball"] = [[i,*r] for i,r in enumerate(track["ball"])]
    return dict(observations=raw,hypotheses=json.dumps(data).encode(),constraints=json.dumps(rules).encode())


def write(folder,src):
    for key,value in project_files(src).items():
        (folder/(key+".json")).write_bytes(value)


class PairedCalibration(unittest.TestCase):
    def test_looping_reversals_keep_independent_winding_and_lengths(self):
        src = dict(marks(),division="2A")
        turns = [("normal","return","throw","return","throw"),
                 ("normal","throw","return","throw","return")]
        wound = [[0.,.2,0.,.2,0.],[.2,0.,.2,0.,.2]]
        src["observations"] = [dict(frame=i,status="uncertain",lines=[]) for i in range(5)]
        times = np.arange(5)/30
        poses = pass_frames([-.2]*5)
        body = np.array([f["body"] for f in poses])
        hands,positions = {},[]
        for k,(side,x) in enumerate((("R",-.2),("L",.2))):
            track = src["tracks"][k]
            track["axle"]["axis"] = [1,0,0]
            track["ball"] = [[k,i,.9] for i in range(5)]
            track["phases"] = [dict(endFrame=i,phase=phase,woundM=wound[k][i])
                               for i,phase in enumerate(turns[k])]
            hands[side] = np.array([f[side] for f in poses])
            hands[side][:,9:13] = [[x,y,.3] for y in (-.045,0.,.029,.05)]
            body[:,10-k] = hands[side][:,0]
            positions.append(np.array([[x,z-.65,.3] for z in wound[k]]))
        frames = reconstruct_cords(body,hands,times,CalibrationPlan(src),lambda p:p,positions)
        clip = Motion(version="yoyo/4",division="2A",name="交替回旋",source="agent",fps=30,
                      duration=5/30,steps=[dict(t=0,title="回旋",note="两绳交替收放")],frames=frames)
        decoded = MotionFile.model_validate_json(motion_json(clip)).expanded
        for k in (0,1):
            self.assertEqual(tuple(f.phase[k] for f in decoded.frames),turns[k])
            self.assertEqual([f.wound[k] for f in decoded.frames],wound[k])
            for f in decoded.frames:
                self.assertAlmostEqual(f.cord_length(k),src["tracks"][k]["cordLength"],places=6)

    def test_shared_interlock_is_explicit_and_binds_both_routes(self):
        src = marks()
        for track in src["tracks"]:
            track["routes"][0]["nodes"].insert(1, "cross")
            track["guides"] = {"cross": [[0,100,170]]}
        self.assertFalse(any(CalibrationPlan(src).interlocks))
        src["interlocks"] = [dict(name="cross", pixels=[[0,100,170],[2,120,180]],
                                  upperFront="R", evidence="两条折返股")]
        with self.assertRaisesRegex(ValueError,"冲突"):
            CalibrationPlan(src)
        for track in src["tracks"]:
            del track["guides"]
        plan = CalibrationPlan(src)
        self.assertEqual(plan.interlocks[1],[([1,1],"R")])
        src["interlocks"][0]["pixels"] = [[1,100,170],[2,120,180]]
        with self.assertRaisesRegex(ValueError,"穿套点"):
            CalibrationPlan(src)
        src["interlocks"][0]["pixels"] = [[0,100,170],[2,120,180]]
        src["tracks"][1]["routes"][0]["nodes"].remove("cross")
        with self.assertRaisesRegex(ValueError,"穿套点"):
            CalibrationPlan(src)

    def test_sparse_interlock_survives_local_bearing_and_finger_release(self):
        src = marks()
        src["interlocks"] = [dict(name="cross", pixels=[[0,100,170],[2,120,180]],
                                  upperFront="R", evidence="中间一帧遮挡，两股仍相扣")]
        src["tracks"][0]["routes"][0]["nodes"].insert(1, "cross")
        src["tracks"][1]["routes"] = [
            dict(startFrame=i, nodes=["L10","cross",*rest], evidence="依次离轴、脱指")
            for i,rest in enumerate((["Y1","L7","Y1"], ["L7","Y1"], ["Y1"]))
        ]
        plan = CalibrationPlan(src)
        self.assertEqual(plan.interlocks, [[([1,1],"R")]]*3)
        self.assertEqual(plan.interlock_gaps(), [])
        src["tracks"][1]["routes"][1]["nodes"].remove("cross")
        with self.assertRaisesRegex(ValueError, "第 1 帧穿套点"):
            CalibrationPlan(src)

    def test_gap_between_holds_is_reported_without_forcing_a_reconnection(self):
        src = marks()
        src["interlocks"] = [dict(name=name, pixels=[[i,100,170]], upperFront="L",
                                  evidence="中间脱出后重新入套")
                             for i,name in ((0,"first"), (2,"second"))]
        for track in src["tracks"]:
            tie, ball = track["routes"][0]["nodes"]
            track["routes"] = [
                dict(startFrame=i, nodes=[tie,*middle,ball], evidence="复核穿套边界")
                for i,middle in enumerate((["first"], [], ["second"]))
            ]
        plan = CalibrationPlan(src)
        self.assertEqual(plan.interlock_gaps(), [dict(startFrame=1, endFrame=1)])
        self.assertEqual(plan.interlocks[1], [])

    def test_interlocked_returns_touch_without_overlapping_and_reverse_order(self):
        for front in ("R","L"):
            frame = dict(R=[[0,0,0]]*10+[[-.2,0,.4]],L=[[0,0,0]]*10+[[.2,0,.4]],
                         strings=[["R10",[0.,0.,.46],"Y0"],["L10",[0.,0.,.40],"Y1"]])
            interlock(frame,[([1,1],front)])
            pair = cord_pair(*(path[1:-1] for path in frame["strings"]))
            self.assertAlmostEqual(pair["centerDistanceMm"],2*CORD_RADIUS*1000,places=5)
            self.assertEqual(pair["crossingCount"],2)
            self.assertTrue(pair["depthAlternates"])
            upper = max(pair["crossings"],key=lambda r:r["xyMm"][1])
            self.assertEqual(upper["depthDeltaMm"]>0,front=="R")

    def test_independent_phase_axis_and_cross_mount(self):
        src = marks()
        src["tracks"][1]["routes"].append(dict(startFrame=1,nodes=["L10","Y0","Y1"],evidence="转折"))
        with self.assertRaisesRegex(ValueError, "第 1 帧.*crossMounts"):
            CalibrationPlan(src)
        src["crossMounts"] = [dict(start=1, end=2, evidence="短股从第一球回到第二球")]
        p = resolve(project_files(src),cord_lengths=[.9,1.])[1]
        self.assertEqual([t["cordLength"] for t in p["tracks"]], [.9,1.])
        self.assertEqual(p.ropes[0].routes[1],["R10","Y0"])
        self.assertEqual(p.ropes[1].routes[1],["L10","Y0","Y1"])
        self.assertEqual(p.ropes[0].tags,["normal"]*3)
        np.testing.assert_allclose(p.ropes[1].wound,[.1,.05,0.])
        self.assertNotEqual(p.axes[1][0], p.axes[1][1])
        p.check_timeline(SamplingPlan(60.,6,2))
        with self.assertRaisesRegex(ValueError,"帧数"):
            p.check_timeline(SamplingPlan(30.,4,1))

    def test_cross_mount_requires_continuity_between_exposures(self):
        src = marks()
        src["crossMounts"] = [dict(start=0, end=2, evidence="两球间的短股持续可见")]
        first, second = src["tracks"]
        first["routes"] = [dict(startFrame=0, nodes=["R10","Y1","Y0"], evidence="入球槽"),
                           dict(startFrame=1, nodes=["R10","Y0"], evidence="第一股离轴")]
        second["routes"].append(dict(startFrame=2, nodes=["L10","Y0","Y1"], evidence="第二股接入"))
        with self.assertRaisesRegex(ValueError, "第 1 帧跨轴短股中断"):
            CalibrationPlan(src)
        second["routes"][1]["startFrame"] = 1
        with self.assertRaisesRegex(ValueError, "第 1 帧跨轴换股"):
            CalibrationPlan(src)
        first["routes"][1]["startFrame"] = 2
        plan = CalibrationPlan(src)
        self.assertEqual([r["cords"] for r in plan.cross_mount_runs], [[0], [0,1], [1]])

    def test_real_release_is_separate_from_interlock_or_local_guides(self):
        src = marks()
        first, second = src["tracks"]
        first["routes"] = [dict(startFrame=i, nodes=["R10",middle,"Y0"], evidence="依次脱出再搭")
                           for i,middle in enumerate(("Y1","turn","Y1"))]
        first["guides"] = {"turn": [[1,10,20]]}
        second["routes"][0]["nodes"].insert(1, "Y1")  # a return to its own bearing
        src["crossMounts"] = [dict(start=i, end=i, evidence="抛开后再搭") for i in (0,2)]
        plan = CalibrationPlan(src)
        self.assertEqual(plan.cross_mount_runs[1], dict(startFrame=1, endFrame=1, cords=[]))
        self.assertEqual(plan.interlock_gaps(), [])
        for start, end in ((0,2),(1,2),(2,1),(2,3)):
            src["crossMounts"][1].update(start=start,end=end)
            with self.subTest(start=start,end=end), self.assertRaisesRegex(ValueError,"跨轴区间"):
                CalibrationPlan(src)

    def test_paired_side_swing_preserves_the_short_strand_and_pickup_side(self):
        path = ROOT/"calibrations"/"76912a4b15a2b46db67b361afc5337bc84e06267e7c5b9b47dfeb2499d2ae08e"
        plan = resolve(sources(path))[1]
        self.assertEqual(plan.cross_mount_runs, [
            dict(startFrame=0,endFrame=186,cords=[]),
            dict(startFrame=187,endFrame=226,cords=[0]),
            dict(startFrame=227,endFrame=273,cords=[0,1]),
            dict(startFrame=274,endFrame=290,cords=[1]),
            dict(startFrame=291,endFrame=309,cords=[])])
        for rope,joint in zip(plan.ropes, ("L7","R7"), strict=True):
            self.assertFalse(rope.supports[298])
            self.assertEqual([r[0]["side"] for r in rope.supports[299:302]], ["down"]*3)
            self.assertNotIn(301, rope.returns)
            self.assertEqual([rope.returns[i] for i in range(302,310)], [(joint,-1)]*8)
        self.assertEqual(plan.ropes[0].returns[111], ("R7",-1))
        self.assertNotIn(111, plan.ropes[1].returns)

    def test_both_index_returns_stay_open_through_descent_and_final_hold(self):
        src = marks()
        for k,track in enumerate(src["tracks"]):
            joint,axle = ("L7","R7")[k],f"Y{k}"
            track["axle"]["axis"] = [0,0,1]
            track["guides"] = {"lead": [[0,100,140]]}
            track["routes"][0]["nodes"][1:] = ["lead",axle,joint,axle]
            track["fingerReturns"] = [dict(start=0,end=2,joint=joint,side=-1,evidence="双股落槽")]
        plan = CalibrationPlan(src)
        def hand(x,y):
            h = [[x,.3,0.]]*21
            h[5:9] = [[x,y,z] for z in (.25,.28,.31,.33)]
            h[9:13] = [[x,y-.035,z] for z in (.23,.26,.28,.3)]
            return h
        guides = [[0.,-.1,.32],[0.,-.13,.31]]
        frames = []
        for i,y in enumerate((0.,-.025,-.04)):
            paths = [[guides[k] if n=="lead" else n for n in rope.routes[i]]
                     for k,rope in enumerate(plan.ropes)]
            frames.append(dict(t=i/30,body=[[0.,.7,0.]]*17,L=hand(.18,y),R=hand(-.18,y),
                               balls=[[.15,-.16,.34],[-.15,-.16,.34]], axes=plan.axes[i],strings=paths))
        lengths = [t["cordLength"] for t in plan["tracks"]]
        constrain(frames,plan["division"],calibration=plan)
        queries = [(i,i+1,(i+u)/30) for i in range(2) for u in np.linspace(0,1,9)]
        for k,total in enumerate(lengths):
            for f in frames:
                self.assertIn(guides[k],f["strings"][k])
                self.assertAlmostEqual(path_length(f,f["strings"][k])+f["unresolved"][k]+f["wound"][k],
                                       total,places=6)
            results = sample(frames,queries,division=plan["division"],surface=True,cord=k)
            for (i,j,t),item in zip(queries,results,strict=True):
                curve = np.array(item["surface"])
                self.assertFalse(sampled_penetrations(frames[i],frames[j],item["u"],curve,k))
                # Split at the pad, excluding the shared turn and the incoming long strand.
                center = frames[i]["balls"][k]
                hub = GEOMETRY["axleRadiusMm"]/1000 + 2*CORD_RADIUS
                near = np.flatnonzero(np.linalg.norm(curve-center,axis=1)<hub)
                turn = near[0]+np.linalg.norm(curve[near[0]:]-center,axis=1).argmax()
                left = curve[near[near<turn][-1]:turn]
                right = curve[turn+1:]
                p,q = closest_pairs(left[:-1],left[1:],right[:-1],right[1:])
                self.assertGreater(np.linalg.norm(p-q,axis=1).min(),2*CORD_RADIUS,(k,t))

        src["tracks"][1]["routes"][0]["nodes"][-3] = "Y0"
        with self.assertRaisesRegex(ValueError,"绕指回股标定不符"):
            CalibrationPlan(src)

    def test_projected_crossing_separates_with_independent_budgets(self):
        src = marks()
        for track in src["tracks"]:
            track["guides"] = {"cross": [[0,100,170]]}
            track["routes"][0]["nodes"].insert(1, "cross")
        plan = CalibrationPlan(src)
        guide = [0., -.21, .4]
        def hand(x):
            points = [[x,.2,.3]]*21
            points[9:13] = [[x,y,.3] for y in (.05,0.,-.025,-.045)]
            return points
        frames = [dict(t=i/30, L=hand(.2), R=hand(-.2), body=[[0.,.7,0.]]*17,
                       balls=[[-.2,-.45,.5],[.2,-.58,.45]], axes=plan.axes[i],
                       strings=[[guide.copy() if node == "cross" else node for node in p.routes[i]]
                                for p in plan.ropes]) for i in range(3)]
        lengths = [t["cordLength"] for t in plan["tracks"]]
        constrain(frames, plan["division"], calibration=plan)
        self.assertEqual(frames[1]["phase"], ["normal","throw"])
        for f in frames:
            for k,total in enumerate(lengths):
                points = [p for p in f["strings"][k] if not isinstance(p,str)]
                self.assertLess(min(np.linalg.norm(np.subtract(p,guide)) for p in points),.003)
                self.assertAlmostEqual(path_length(f,f["strings"][k])+f["unresolved"][k]+f["wound"][k],
                                       total,places=6)

    def test_open_turns_keep_their_own_depth_before_binding(self):
        src = marks()
        for i,track in enumerate(src["tracks"]):
            track["guides"] = {"turn":[[0,0,-.21]]}
            track["routes"][0]["nodes"].insert(1,"turn")
            track["guideDepthMm"] = [[1,dict(turn=(-80 if i==0 else 35))]]
        plan = CalibrationPlan(src)
        poses = pass_frames((-.2,-.2,-.2))
        hands = {key:np.array([f[key] for f in poses]) for key in ("R","L")}
        for key,x in (("R",-.2),("L",.2)):
            hands[key][:,9:13] = [[x,y,.3] for y in (.05,0.,-.025,-.045)]
        body = np.array([f["body"] for f in poses])
        positions = [np.tile([x,-.45,z],(3,1)) for x,z in ((-.2,.50),(.2,.45))]
        frames = reconstruct_cords(body,hands,np.arange(3)/30,plan,lambda p:p,positions)
        for i,z in enumerate((.42,.485)):
            points = [p for p in frames[1]["strings"][i] if not isinstance(p,str)]
            self.assertLess(min(np.linalg.norm(np.array(p)-[0,-.21,z]) for p in points),1e-6)
        src["tracks"][0]["guideDepthMm"] = [[1,dict(absent=-60)]]
        with self.assertRaisesRegex(ValueError,"不在本帧"):
            CalibrationPlan(src)
        for track in src["tracks"]:
            del track["guides"]
        src["tracks"][0]["guideDepthMm"] = []
        src["interlocks"] = [dict(name="turn",pixels=[[0,100,170],[2,120,180]],
                                  upperFront="R",evidence="同一对折返")]
        with self.assertRaisesRegex(ValueError,"共享穿套点"):
            CalibrationPlan(src)

    def test_identity_and_material_errors(self):
        support = dict(type="support", joint="L10", along=.5, side="auto", layer=0, evidence="指面")
        for invalid in (
            dict(ball=[[0,0,1.]]*2),
            dict(guides={"~L7": [[0, 10, 20]]}),
            dict(routes=[dict(startFrame=0, nodes=[support, "Y1"], evidence="系绳端不能用支点")]),
            dict(routes=[dict(startFrame=0,nodes=["R10","Y1"],evidence="错手")]),
            dict(routes=[dict(startFrame=0,nodes=["L10","Y0"],evidence="错轴")]),
            dict(routes=[dict(startFrame=0,nodes=["L10","Y1"],evidence="起始"),
                         dict(startFrame=1,nodes=["L10","R7","Y0","Y1"],evidence="跳变")]),
            dict(phases=[dict(endFrame=0,phase="normal",woundM=.1),
                         dict(endFrame=2,phase="return",woundM=0.)]),
        ):
            src = marks()
            src["tracks"][1].update(invalid)
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                CalibrationPlan(src)

    def test_review_separates_balls_and_duplicate_exposures(self):
        image = np.zeros((100,200,3), np.uint8)
        image[34:43,34:67] = image[58:67,34:67] = 255
        image[34:67,134:143] = image[34:67,158:167] = 255
        sample = SamplingPlan(30,3,1)
        src = dict(marks(),pixelsPerMeter=800)
        for k,track in enumerate(src["tracks"]):
            track["ball"] = [[50+k*100,50,1]]*3
            track["axle"]["axis"] = [0,1,0]
        src["tracks"][1]["routes"][0]["nodes"].insert(1,"Y0")
        src["crossMounts"] = [dict(start=0,end=2,evidence="对侧搭轴")]
        opening = opening_motion()
        frame = dict(opening.frames[0].model_dump(),strings=[["R10","Y0"],["L10","Y0","Y1"]],
                     balls=[[0,-.5,.45],[.35,-.6,.45]],axes=[[0,1,0],[1,0,0]],
                     phase=["normal","normal"],wound=[0,0],unresolved=[.01,.36])
        clip = Motion(version="yoyo/4",division="3A",name="双球",source="agent",fps=30,duration=.1,
                      steps=opening.steps,frames=[dict(frame,t=sample.time(i)) for i in range(3)])
        with TemporaryDirectory() as folder:
            root = Path(folder)
            video, motion, report = (root/name for name in ("input.video","motion.json","review.json"))
            video.write_bytes(b"paired")
            src["sha256"] = digest(video)
            write(root,src)
            motion.write_text(motion_json(clip),encoding="utf8")
            with patch("copycat.checks.review.open_video",return_value=nullcontext((sample,[image]*3))):
                compare(video,motion,report=report,calibration=root,substeps=2,at=[.01])
            result = json.loads(report.read_bytes())
        self.assertEqual(result["coverage"]["verificationStatus"],"unchecked")
        self.assertEqual(result["supportAudit"]["mismatchedFrames"],[])
        self.assertEqual([row["cord"] for row in result["player"]],[0,1])
        first,second = result["axles"]
        self.assertEqual([first["ball"],second["ball"]],[0,1])
        self.assertEqual(first["mismatchedFrames"],[])
        self.assertEqual(second["mismatchedFrames"],[0,1,2])
        for row,angle in zip(result["axles"],[90,0]):
            evidence, = row["cupProjection"]["samples"]
            self.assertEqual((evidence["frame"],evidence["angleDeg"],evidence["errorDeg"]),(0,angle,0))
        self.assertEqual(compare_reports(result,result)["lines"]["status"],"noCommonSpans")

    def test_binding(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            video = root/"sample.video"
            video.write_bytes(b"paired")
            src = dict(marks(),sha256=digest(video))
            write(root,src)
            self.assertIsInstance(lookup(video,"3A",root),CalibrationPlan)
            with self.assertRaisesRegex(ValueError,"hypothesis"):
                lookup(video,"3A",root,hypothesis="other")
            video.write_bytes(b"different")
            with self.assertRaisesRegex(ValueError,"不匹配"):
                lookup(video,"3A",root)

    def test_automatic_pair_selection_matches_both_video_and_division(self):
        with TemporaryDirectory() as folder, patch("copycat.analysis.calibration.ROOT",Path(folder)):
            video = Path(folder)/"sample.video"
            video.write_bytes(b"paired")
            src = dict(marks(),division="2A",sha256=digest(video))
            project = Path(folder)/"calibrations"/src["sha256"]
            project.mkdir(parents=True)
            write(project,src)
            self.assertIsInstance(lookup(video,"2A"),CalibrationPlan)
            self.assertIsNone(lookup(video,"3A",cord_lengths=[.05]))
            with self.assertRaisesRegex(ValueError,"不匹配"):
                lookup(video,"3A",project)

    def test_ball_order_controls_a_clear_pass_and_survives_rounding(self):
        for side,sign in (("front",1),("back",-1)):
            with self.subTest(side=side):
                mark = dict(start=0,end=2,relativeTo="Y1",side=side,minGapMm=70.003,
                            evidence="两球错开，斜股掠过另一根绳")
                p = CalibrationPlan(dict(marks(),depthOrder=[mark]))
                frames = pass_frames((-.3,-.2,-.1))
                resolve_depth(frames,p)
                check_depth_order(frames,p)
                for i,frame in enumerate(frames):
                    first,second = frame["balls"]
                    self.assertAlmostEqual(first[0],-.3+.1*i)
                    self.assertGreaterEqual(sign*(first[2]-second[2]),.070003)
                frames[1]["balls"].reverse()
                with self.assertRaisesRegex(ValueError,"第 1 帧.*Y1"):
                    check_depth_order(frames,p)

    def test_observed_order_wins_over_prior_across_sweep(self):
        mark = dict(start=1,end=1,relativeTo="Y1",side="front",evidence="前股遮住后球")
        p = CalibrationPlan(dict(marks(),depthOrder=[mark]))
        frames = pass_frames((-.2,.2,.3))
        resolve_depth(frames,p)
        for f in frames[:2]:
            near,far = f["balls"]
            self.assertGreater(near[2]-far[2],2*ball_radius(p["division"]))
        reverse = dict(mark,start=0,end=0,side="back")
        p = CalibrationPlan(dict(marks(),depthOrder=[mark,reverse]))
        with self.assertRaisesRegex(ValueError,"连续重叠"):
            resolve_depth(pass_frames((-.2,.2,.3)),p)
        with self.assertRaisesRegex(ValueError,"标注重叠"):
            CalibrationPlan(dict(marks(),depthOrder=[mark,mark]))
        with self.assertRaisesRegex(ValueError,"越界"):
            CalibrationPlan(dict(marks(),depthOrder=[dict(mark,end=3)]))

    def test_swept_overlap_between_exposures_preserves_xy_and_near_ball(self):
        p = CalibrationPlan(marks())
        frames = pass_frames((-.2,.2,.3))
        resolve_depth(frames,p)
        for i,x in enumerate((-.2,.2)):
            near,far = reversed(frames[i]["balls"])
            self.assertEqual([far[0],near[0]],[x,-x])
            self.assertGreater(near[2]-far[2],2*ball_radius(p["division"]))
