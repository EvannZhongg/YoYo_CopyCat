import unittest
from unittest.mock import patch

import numpy as np

from copycat.analysis import calibration
from copycat.analysis.analyze import analyze, discard_detours
from copycat.physics.cord import Groove, track_contacts, fit_slack, fit_trace, phase_schedule
from copycat.motion import ROOT, RIG, Motion, CORD_RADIUS, reference, ball_profile
from copycat.checks.linecheck import check_frames, compare_lines, enforce, validate_observations, weak_span
from copycat.physics.fingers import audit, closest_pairs, contacts, finger_report
from copycat.physics.dynamics import closest, predict
from copycat.physics.factors import length_gradient
from copycat.physics.armcord import arm_gaps
from copycat.physics.torso import arm_torso_gap
from copycat.checks.ballcheck import audit_ball, clearance, inspect_surface
from copycat.playback import sample
from copycat.checks.review import player_checks
from calibration_projects import layered_projects, single_plan


def depth_bounds(frame, behind, radius):
    """Allowed Z interval at the measured XY, including occluded passes."""
    ball = np.asarray(frame["balls"][0])
    body = np.asarray(frame["body"])
    lo,hi = .155,1.1
    for side,el,wr in (("L",7,9),("R",8,10)):
        hand = np.asarray(frame[side])
        fingers = hand[1:].reshape(5,4,3)
        mid = ((fingers[:,1:]+fingers[:,:-1])*.5).reshape(-1,3)
        pts = np.vstack([hand,mid,np.linspace(hand[0],hand[9],7),
                         np.linspace(body[el],body[wr],21),
                         np.linspace(body[el-2],body[el],21)])
        radii = np.r_[np.full(36,.013),np.full(7,.042),
                      np.linspace(.056,.035,21),np.linspace(.069,.052,21)]
        distance2 = ((pts[:,:2]-ball[:2])**2).sum(1)
        dz2 = (radius+radii+.004)**2-distance2
        valid = dz2>0
        if not valid.any():
            continue
        z = pts[valid,2]
        dz = np.sqrt(dz2[valid])
        if side in behind:
            hi = min(hi,(z-dz).min())
        else:
            lo = max(lo,(z+dz).max())
    return lo,hi


def line_plan(rows):
    return single_plan(dict(division="1A",name="test",fps=30,sha256="a"*64,
        ball=[[0,0,1]]*2,pixelsPerMeter=1,observations=rows,cordLength=1.,
        depth=[dict(frame=0,shoulderYawDeg=0,rightZ=0,leftZ=0,ballZ=[0])],
        grips=[[0,0,0,0,0]],steps=[dict(startFrame=0,title="test",note="test")],
        axle=dict(axis=[0,0,1],evidence="test",turns=[]),routes=[dict(startFrame=0,nodes=["R10","Y0"])]))


class Tracking(unittest.TestCase):
    def test_butterfly_shell_and_bearing(self):
        self.assertAlmostEqual(CORD_RADIUS,.00055)
        for z,collision in [(0,False),(.004,True),(-.004,True)]:
            shell,axle = clearance([[.032,0,z],[.006,0,z]],[0,0,0],[0,0,1],ball_profile("1A"))
            self.assertEqual(shell<0,collision)
            self.assertGreater(axle,0)
        _,axle = clearance([[-.03,0,0],[.03,0,0]],[0,0,0],[0,0,1],ball_profile("1A"))
        self.assertLess(axle,0)
    def test_arm_clearance_uses_whole_segments(self):
        body = np.zeros((17,3))
        body[9] = [0,0,.265]
        # Both cord vertices are outside but the edge crosses the forearm.
        path = np.array([[-.2,0,.12],[.2,0,.12]])
        gaps,u,_ = arm_gaps(body,path)
        radius_at_crossing = .059 + (.035 - .059) * .12 / .265
        self.assertAlmostEqual(gaps[1,0],-radius_at_crossing-CORD_RADIUS)
        self.assertAlmostEqual(u[1,0],.5)
        parallel = np.array([[.08,0,0],[.08,0,.265],[.08,0,.265]])
        gaps,_,_ = arm_gaps(body,parallel)
        self.assertAlmostEqual(gaps[1,0],.08-.059-CORD_RADIUS)
        self.assertTrue(np.isfinite(gaps).all())

    def test_observation_coverage_and_occlusion(self):
        line = [[0,0],[40,0]]
        marks = [dict(frame=0,status="partial",lines=[line]),
                 dict(frame=1,status="not_visible",lines=[])]
        spec = dict(ball=[[0,0,1]]*2,pixelsPerMeter=1,observations=marks)
        f = dict(t=0,balls=[[0,0,0]],strings=[[[20,0,0],[0,0,0]]])
        validate_observations(spec,2)
        rows = check_frames([f,f],line_plan(marks))
        self.assertEqual(rows[0]["edges"],[20])
        self.assertIsNone(rows[0]["passed"])
        self.assertNotIn("extra",rows[0])
        self.assertNotIn("edges",rows[1])
        with self.assertRaises(ValueError):
            validate_observations(spec,3)
        for edit in [dict(frame=0),dict(lines=[line]),dict(status="pending"),
                     dict(status="partial"),dict(status="visible",lines=[])]:
            with self.assertRaises(ValueError):
                validate_observations(dict(observations=[marks[0],marks[1]|edit]),2)
        with self.assertRaises(ValueError):
            validate_observations(spec|dict(paired=[[0,1]]),2)

    def test_segment_interior_parallel_and_zero(self):
        a = np.array([[0.,0,0],[0.,0,2],[0.,0,3]])
        b = a+[1,0,0]
        c = np.array([[.5,-1.,0],[.25,.2,2],[.5,0,3.01]])
        d = np.array([[.5,1.,0],[.75,.2,2],[.5,0,3.01]])
        p,q = closest_pairs(a,b,c,d)
        np.testing.assert_allclose(np.linalg.norm(p-q,axis=1),[0,.2,.01],atol=1e-10)
        self.assertEqual(contacts(["R10","Y0","L7","L11","Y0"]),{7,1,2})

    def test_material_prediction_and_arc_gradient(self):
        f = dict(t=0,strings=[[[0,0,0],[1,0,0]]])
        g = dict(t=.1,strings=[[[.1,0,0],[.3,0,0],[1.1,0,0]]])
        xy = predict([f,g],np.array([.5]),.1)
        self.assertGreater(xy[0,0],.6)
        self.assertAlmostEqual(xy[0,1],-.0981)
        p = np.array([[0.,0,0],[.3,.1,.2],[.6,.2,.1]])
        length,grad = length_gradient(p)
        p[1,0] += 1e-7
        self.assertAlmostEqual((length_gradient(p)[0]-length)*1e7,grad[1,0],places=5)

    def test_short_missing_side_and_unobserved_sag(self):
        a,b,c = [0,0],[100,0],[100,12]
        errors,extra = compare_lines(np.array([b,a,c]),[[a,b],[a,c],[b,c]],[])
        self.assertAlmostEqual(extra,0)
        self.assertGreater(errors[2],5)
        errors,extra = compare_lines(np.array([a,b,[50,19],a]),[[a,b]],[])
        self.assertAlmostEqual(errors[0],0)
        self.assertAlmostEqual(extra,19)
        f = dict(t=0,balls=[a+[0]],strings=[[a+[0],b+[0],[50,-19,0],a+[0]]])
        with self.assertRaisesRegex(ValueError,"线位超限"):
            enforce([f,f],line_plan([dict(frame=i,status="visible",limit=3,lines=[[a,b]],masks=[])
                                      for i in range(2)]))

    def test_review_queue_tracks_missing_contrast(self):
        image = np.zeros((60,120),np.uint8)
        image[20,10:111] = 180
        self.assertLess(weak_span(image,[[10,20],[110,20]],[]),1)
        self.assertGreater(weak_span(image,[[10,34],[110,34]],[]),95)

    def test_trace_depth_and_infeasible_length(self):
        route = ["R10","bend","Y0"]
        def sample():
            return dict(t=0,R=[[0.,0.,.2]]*21,balls=[[.4,0.,.5]],
                        strings=[["R10",[.2,.1,0.],"Y0"]])
        f = sample()
        fit_trace(f,0,route,.54,.005,groove=Groove.for_division("1A"))
        self.assertAlmostEqual(f["strings"][0][1][2],.35)
        with self.assertRaisesRegex(ValueError,"像素容差"):
            fit_trace(sample(),0,route,1.,.005,groove=Groove.for_division("1A"))

    def test_planar_slack(self):
        f = dict(t=0,strings=[[[0,0,.3],[.4,0,.5]]])
        fit_slack(f,0,.54)
        p = np.array(f["strings"][0])
        np.testing.assert_allclose(p[:,2],.3+p[:,0]/2,atol=.000002)
        self.assertLess(p[:,1].min(),0)

    def test_transition_detection(self):
        fs = [dict(strings=[["R10","Y0"]],R=[[0,0,0]]*21,balls=[[x,0,0]],confidence=[.9])
              for x in (.05,.32,.7,1.,.95,.83,1.,.75,.45,.08)]
        tags,wound = phase_schedule(fs,0,1.,None)
        self.assertEqual(tags,["throw"]*4+["normal"]*3+["return"]*3)
        self.assertAlmostEqual(wound[-1],.92)
        fs[1]["confidence"]=[.1]
        self.assertNotIn("throw",phase_schedule(fs,0,1.,None)[0])

    def test_contact_evidence(self):
        paths = [["R10","Y0"],["R10","L7","Y0"],["R10","Y0","L7","Y0"]]
        def solve(obs,scores,gap=0.):
            frames = [dict(strings=[paths[k]],R=[[0.,0.,0.]]*21,L=[[.3,gap,0.]]*21,
                           balls=[[.31,0.,0.]],confidence=[q]) for k,q in zip(obs,scores)]
            track_contacts(frames,0,1.1)
            return [paths.index(f["strings"][0]) for f in frames]
        self.assertEqual(solve([0,0,0,1,0,0],[1]*6),[0]*6)
        self.assertEqual(solve([0,0,0,1,1,1],[1]*3+[.2]*3),[0]*6)
        self.assertEqual(solve([0,0,0,1,1,1],[1]*6,.22),[0]*6)
        states = [0]*4+[1]*4+[2]*4
        self.assertEqual(solve(states,[1]*12),states)

    def test_detour_and_real_turn(self):
        path = np.array([[x,0.] for x in (0,10,20,130,40,50,60,70,80,70,60,50)])
        confidence = np.ones(len(path))
        discard_detours(path, confidence, np.full(len(path),100))
        self.assertEqual(np.flatnonzero(confidence==0).tolist(),[3])

    def test_content_binding(self):
        marks = next(layered_projects(),None)
        if marks is None:
            self.skipTest("No local calibration")
        with self.assertRaisesRegex(ValueError,"视频内容"):
            calibration.lookup(ROOT/"copycat"/"motion.py","1A",marks)


class RecordedMotion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        video = ROOT/"tests"/"video_test"/"4e3a5692c7cb77df1ad0041a6aba3725.mp4"
        cls.spec = calibration.lookup(video,"1A")
        if not cls.spec:
            raise AssertionError("The tracked recording must have matching calibration")
        with patch.object(calibration,"reconstructed",wraps=calibration.reconstructed) as solve:
            # The tower and triangle assertions below require exact 1.16 m
            # even between exposures, including the measured junctions.
            cls.clip = analyze(video,length_mode="fixed")
            points = solve.call_args.args[0]
        cls.origin = calibration.filtered(points[:,[5,6]].mean(1),2)
        cls.frames = cls.clip.model_dump()["frames"]
        cls.poses = [{k:np.array(f[k]) for k in ("body","L","R","balls")} for f in cls.frames]

    def test_projection_and_timing(self):
        m = self.clip
        self.assertEqual((m.source,m.duration,m.fps,len(m.frames)),("agent",6,30,180))
        self.assertTrue(all(f.axes==[(0.,0.,1.)] for f in m.frames))
        np.testing.assert_allclose([f.t for f in m.frames],np.arange(180)/30,atol=1e-6)
        ball = np.array([f.balls[0] for f in m.frames])
        xy = self.origin+ball[:,:2]*[1,-1]*self.spec["pixelsPerMeter"]
        np.testing.assert_allclose(xy,np.asarray(self.spec.ropes[0]["ball"])[:,:2],atol=.005)
        self.assertEqual([i for i,f in enumerate(m.frames) if not f.confidence[0]],[17,21,46])
        self.assertLess(abs(np.diff(ball[:,2])).max(),.05)
        self.assertLess(np.linalg.norm(np.diff(ball,axis=0),axis=1).max(),.22)
        for i,side,idx in [(17,"R",10),(21,"R",10),(46,"L",7)]:
            self.assertLess(ball[i,2],self.poses[i][side][idx,2]-.04)
        for i in (69,120):
            self.assertGreater(ball[i,2],self.poses[i]["R"][10,2])

    def test_all_observations_and_finger_clearance(self):
        frames = self.frames
        rows = check_frames(frames,self.spec)
        self.assertEqual(len(rows),180)
        self.assertEqual(sum(r["passed"] is True for r in rows),34)
        self.assertTrue(all(len(rows[i]["edges"])==3 for i in range(143,150)))
        self.assertFalse(any(r["passed"] is False for r in rows))
        self.assertLess(np.mean([max(r["edges"]) for r in rows]),6)
        for i,f in enumerate(frames):
            self.assertFalse(finger_report(f)["nearMm"],i)
            for side in ("L","R"):
                bones = np.diff(np.array(f[side][1:]).reshape(5,4,3),axis=1)
                np.testing.assert_allclose(np.linalg.norm(bones,axis=2),RIG["fingers"],atol=.00004)
        # Whole-clip sweep on a quarter-frame grid. The reported forearm
        # pass and contact transitions also have their own dense checks.
        report = audit(frames,self.clip.division,steps=4)
        self.assertEqual(report["samples"],(len(frames)-1)*3)
        self.assertGreater(report["minArmClearanceMm"],0)
        self.assertLess(report["maxLengthErrorMm"],.001)
        self.assertEqual(report["penetrations"],[])

    def test_forearm_pass_at_1040_ms(self):
        frames = self.frames
        # Include the exact reported time and both boundaries. Use a
        # separate dense sphere sweep against every player edge.
        stamps = [f["t"] for f in frames]
        queries = []
        for ms in range(900,1201):
            i = np.searchsorted(stamps,ms/1000,side="right").item()-1
            queries.append((i,i+1,ms/1000))
        for (i,j,t),result in zip(queries,sample(frames,queries,division=self.clip.division),strict=True):
            u = result["u"]
            body = self.poses[i]["body"]*(1-u)+self.poses[j]["body"]*u
            xyz = np.asarray(result["path"])
            forearm = np.linspace(body[7],body[9],101)
            _,_,near = closest(forearm,xyz[:-1],xyz[1:])
            gap = np.linalg.norm(forearm-near,axis=1)-np.linspace(.059,.035,101)-CORD_RADIUS
            self.assertGreater(gap.min(),0,(t,gap.min()))
            self.assertAlmostEqual(result["length"],1.16,delta=.00001)
            if t==1.04:
                self.assertEqual((i,j),(31,32))
                self.assertGreater(gap.min(),.005)
                self.assertGreater(arm_gaps(body,xyz)[0].min(),0)

    def test_tower_projection(self):
        # Pixel observations in the 592 x 1280 source (not the preview).
        for i,high,low in [(90,[254,609],[250,631]),(91,[254,609],[250,631]),
                           (92,[241,612],[235,635]),(93,[234,617],[227,638]),
                           (94,[231,622],[222,643]),(95,[234,626],[224,647]),
                           (96,[239,631],[227,651]),(97,[239,631],[227,651]),
                           (98,[239,639],[230,656])]:
            frame = self.frames[i]
            path = frame["strings"][0]
            self.assertEqual([reference(k) for k in path if reference(k)],["R10","Y0","L7","R7","Y0"])
            p = np.array([calibration.anchor(frame,k) for k in path])
            # The contact arc can add a different number of vertices on
            # each exposure. Locate the material junctions, not mesh slots.
            h,l,h2,l2 = [j for j,k in enumerate(path) if isinstance(k,tuple) and path.count(k)==2]
            np.testing.assert_array_equal(p[[h,l]],p[[h2,l2]])
            xy = self.origin[i]+p[:,:2]*[338,-338]
            self.assertLess(np.linalg.norm(xy[h]-high),4)
            self.assertLess(np.linalg.norm(xy[l]-low),4)
            # The two inner diagonals cross in projection only.
            a,b,c,d = p[[h-1,h,l,l+1]]
            u,v = np.linalg.solve(np.stack([b-a,c-d],axis=1)[:2],(c-a)[:2])
            self.assertTrue(0<u<1 and 0<v<1)
            self.assertGreater(abs((a+u*(b-a)-c-v*(d-c))[2]),.001)
        self.assertNotIn("L7",list(map(reference,self.clip.frames[99].strings[0])))

    def test_groove_entry_at_2950_ms(self):
        frames = self.frames
        self.assertEqual(frames[88]["strings"][0].count("Y0"),1)
        self.assertEqual(frames[89]["strings"][0].count("Y0"),2)
        stamps = [f["t"] for f in frames]
        queries = []
        for ms in range(2850,3201):
            i = np.searchsorted(stamps,ms/1000,side="right").item()-1
            queries.append((i,i+1,ms/1000))
        for (i,j,t),result in zip(queries,sample(frames,queries,division=self.clip.division,surface=True),strict=True):
            u = result["u"]
            # The material path still visits the hub. Verify the routed tube
            # against both halves, including the new finger arc samples.
            shell,bearing = inspect_surface(frames[i],frames[j],result,ball_profile(self.clip.division))
            self.assertGreater(shell,0,t)
            self.assertGreaterEqual(bearing,-1e-9,t)
            self.assertAlmostEqual(result["length"],1.16,delta=.00001)
            if t==2.95:
                self.assertEqual((i,j),(88,89))
                self.assertAlmostEqual(u,.5)
                self.assertGreater(shell,.001)
        report = audit_ball(frames,self.clip.division,steps=4)
        self.assertEqual(report["samples"],(len(frames)-1)*4+1)
        self.assertFalse(report["failedSeconds"])
        self.assertFalse(report["penetrations"])

    def test_triangle_entry_at_4220_ms(self):
        frames = self.frames
        row, = player_checks(frames,self.spec,[4.22])
        self.assertEqual(row["between"],[126,127])
        self.assertAlmostEqual(row["fraction"],.6,places=4)
        self.assertTrue(row["passed"])
        stamps = [f["t"] for f in frames]
        queries = []
        for ms in range(4100,4361):
            i = int(np.searchsorted(stamps,ms/1000,side="right"))-1
            queries.append((i,i+1,ms/1000))
        turns = []
        for (i,j,t),item in zip(queries,sample(frames,queries,division=self.clip.division,surface=True),strict=True):
            def blend(key):
                return (1-item["u"])*np.array(frames[i][key][0])+item["u"]*np.array(frames[j][key][0])
            center,axis = blend("balls"),blend("axes")
            shell,bearing = inspect_surface(frames[i],frames[j],item,ball_profile(self.clip.division))
            self.assertGreater(shell,0,t)
            self.assertGreaterEqual(bearing,-1e-9,t)
            self.assertAlmostEqual(item["length"],1.16,delta=.00001)
            if t<4.2:
                continue
            # Check the actual arc geometry, including on opposite sides
            # of the angle cut. The terminal tangent is a separate visit.
            axis /= np.linalg.norm(axis)
            p = np.array(item["surface"])-center
            radial = p-np.outer(p@axis,axis)
            near = np.flatnonzero(np.linalg.norm(radial,axis=1)<.0051)
            mounted,tail = np.split(near,np.flatnonzero(np.diff(near)>1)+1)
            a,b = radial[mounted[:-1]],radial[mounted[1:]]
            turns.append(np.arctan2(np.cross(a,b)@axis,(a*b).sum(1)).sum())
            # The approaching doubled side must fit two cord diameters.
            a,b = closest_pairs(p[mounted[0]-1:mounted[-1]],p[mounted[0]:mounted[-1]+1],
                                p[tail[0]-1:-1],p[tail[0]:])
            self.assertGreaterEqual(np.linalg.norm(a-b,axis=1).min(),2*CORD_RADIUS,t)
        self.assertLess(max(abs(np.diff(turns))),np.deg2rad(15))
        self.assertLess(turns[0],np.pi)
        self.assertGreater(turns[-1],np.pi)

    def test_triangle_and_tower_interpolation(self):
        times = [3.05,4.36]+[start+k/240 for start,count in ((3,65),(4.3,17))
                             for k in range(count)]
        rows = player_checks(self.frames,self.spec,times)
        for row in rows:
            self.assertTrue(row["passed"],row)
            self.assertAlmostEqual(row["length"],1.16,delta=.00001)
        self.assertEqual(rows[1]["between"],[130,131])
        self.assertLess(max(*rows[1]["edges"],rows[1]["extra"]),self.spec["observations"][130]["limit"])

    def test_rig_and_clearance(self):
        visibility = [set() for _ in self.poses]
        for start,stop,side in self.spec.ropes[0]["behind"]:
            for row in visibility[start:stop+1]:
                row.add(side)
        for i,a in enumerate(self.poses):
            for j,k,length in [(5,6,"shoulders"),(5,7,"upperArm"),(6,8,"upperArm"),
                               (7,9,"forearm"),(8,10,"forearm")]:
                self.assertAlmostEqual(np.linalg.norm(a["body"][j]-a["body"][k]),
                                       RIG[length],delta=.00002)
            b = self.poses[min(i+1,len(self.poses)-1)]
            for u in np.arange(8)/8:
                pose = {k:x*(1-u)+b[k]*u for k,x in a.items()}
                lo,hi = depth_bounds(pose,visibility[i+int(u>=.5 and i+1<len(visibility))],.03574)
                z = pose["balls"][0,2]
                self.assertTrue(lo-.0001<=z<=hi+.0001,(i,u,z,lo,hi))
                for side in "LR":
                    gap = arm_torso_gap(pose["body"],side)
                    self.assertTrue(np.isfinite(gap) and gap>0,(i,u,side,gap))

    def test_one_cord(self):
        for f in self.clip.frames:
            self.assertEqual(f.phase,["normal"])
            self.assertEqual(f.wound,[0.])
            self.assertEqual(len(f.strings),1)
            self.assertEqual((f.strings[0][0],f.strings[0][-1]),("R10","Y0"))
            self.assertAlmostEqual(f.cord_length(0),self.spec.ropes[0]["cordLength"],delta=.00001)
        invalid = self.clip.model_dump()
        invalid["frames"][46]["strings"][0].insert(2,(.4,-.4,.6))
        with self.assertRaisesRegex(ValueError,"总长不守恒"):
            Motion.model_validate(invalid)
        invalid = self.clip.model_dump()
        path = invalid["frames"][47]["strings"][0]
        i,j = path.index("Y0"),list(map(reference,path)).index("L7")
        path[i],path[j] = path[j],path[i]
        with self.assertRaisesRegex(ValueError,"接触顺序跳变"):
            Motion.model_validate(invalid)

    def test_arm_transfer(self):
        frames = self.frames
        def cord(i):
            f = frames[i]
            return np.array([calibration.anchor(f,k) for k in f["strings"][0]])

        self.assertEqual(frames[45]["strings"][0].count("Y0"),1)
        self.assertEqual(frames[46]["strings"][0].count("Y0"),2)
        # Until interception the pickup point moves with the wrist, not
        # with the much faster incoming axle.
        wrist_step = self.poses[46]["L"][0]-self.poses[45]["L"][0]
        hit = frames[46]["strings"][0].index("Y0")
        np.testing.assert_allclose(cord(46)[hit]-cord(45)[hit],wrist_step,atol=.00002)
        self.assertGreater(np.linalg.norm(cord(45)[hit]-cord(45)[-1]),.08)
        deviations = []
        for i in (46,47,48):
            p = cord(i)
            axle = frames[i]["strings"][0].index("Y0")
            self.assertTrue(np.array_equal(p[axle],p[-1]))
            v = calibration.normalize(p[axle]-p[0])
            deviations.append(np.linalg.norm(np.cross(p[[12,15]]-p[0],v),axis=1).max())
        self.assertGreater(deviations[0],deviations[1])
        self.assertGreater(deviations[1],.01)
        self.assertLess(deviations[2],.00002)
        # Check the moving strand against the tapered left forearm.
        queries = []
        for i in range(43,48):
            a,b = frames[i]["t"],frames[i+1]["t"]
            queries.extend((i,i+1,a+u*(b-a)) for u in np.arange(8)/8)
        for (i,j,_),row in zip(queries,sample(frames,queries,division=self.clip.division),strict=True):
            p,u = np.asarray(row["path"]),row["u"]
            body = self.poses[i]["body"]*(1-u)+self.poses[j]["body"]*u
            arm = np.linspace(body[7],body[9],61)
            points = np.linspace(p[:hit],p[1:hit+1],12).reshape(-1,3)
            distances = np.linalg.norm(arm[:,None]-points,axis=2)
            self.assertGreater((distances.min(1)-np.linspace(.055,.033,61)).min(),CORD_RADIUS)

