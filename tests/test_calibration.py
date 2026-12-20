import unittest
from unittest.mock import patch

import numpy as np

import calibration
from analyze import analyze, discard_detours
from cord import track_contacts, fit_slack, fit_trace, phase_schedule
from motion import ROOT, RIG, Motion
from linecheck import compare_lines, enforce, weak_span
from review import player_checks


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


class Tracking(unittest.TestCase):
    def test_short_missing_side_and_unobserved_sag(self):
        a,b,c = [0,0],[100,0],[100,12]
        errors,extra = compare_lines(np.array([b,a,c]),[[a,b],[a,c],[b,c]],[])
        self.assertAlmostEqual(extra,0)
        self.assertGreater(errors[2],5)
        errors,extra = compare_lines(np.array([a,b,[50,19],a]),[[a,b]],[])
        self.assertAlmostEqual(errors[0],0)
        self.assertAlmostEqual(extra,19)
        f = dict(t=0,strings=[[a+[0],b+[0],[50,-19,0],a+[0]]])
        with self.assertRaisesRegex(ValueError,"线位超限"):
            enforce([f],dict(ball=[[0,0,1]],pixelsPerMeter=1,visible=[[0,3,[[a,b]],[]]]))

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
        fit_trace(f,0,route,.54,.005)
        self.assertAlmostEqual(f["strings"][0][1][2],.35)
        with self.assertRaisesRegex(ValueError,"像素容差"):
            fit_trace(sample(),0,route,1.,.005)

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
        marks = next((ROOT/"calibrations").glob("*.json"),None)
        if marks is None:
            self.skipTest("No local calibration")
        with self.assertRaisesRegex(ValueError,"视频内容"):
            calibration.lookup(ROOT/"motion.py","1A","R",marks)


class RecordedMotion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        video = ROOT/"video_test"/"4e3a5692c7cb77df1ad0041a6aba3725.mp4"
        if not video.exists():
            raise unittest.SkipTest("Local recording absent")
        cls.spec = calibration.lookup(video,"1A","R")
        if not cls.spec:
            raise unittest.SkipTest("Recording changed or annotations absent")
        with patch.object(calibration,"reconstructed",wraps=calibration.reconstructed) as solve:
            cls.clip = analyze(video)
            points = solve.call_args.args[0]
        cls.origin = calibration.filtered(points[:,[5,6]].mean(1),2)
        cls.poses = [{k:np.array(getattr(f,k)) for k in ("body","L","R","balls")}
                     for f in cls.clip.frames]

    def test_projection_and_timing(self):
        m = self.clip
        self.assertEqual((m.source,m.duration,m.fps,len(m.frames)),("agent",6,30,180))
        np.testing.assert_allclose([f.t for f in m.frames],np.arange(180)/30,atol=1e-6)
        ball = np.array([f.balls[0] for f in m.frames])
        xy = self.origin+ball[:,:2]*[1,-1]*self.spec["pixelsPerMeter"]
        np.testing.assert_allclose(xy,np.asarray(self.spec["ball"])[:,:2],atol=.005)
        self.assertEqual([i for i,f in enumerate(m.frames) if not f.confidence[0]],[17,21,46])
        self.assertLess(abs(np.diff(ball[:,2])).max(),.05)
        self.assertLess(np.linalg.norm(np.diff(ball,axis=0),axis=1).max(),.22)
        for i,side,idx in [(17,"R",10),(21,"R",10),(46,"L",7)]:
            self.assertLess(ball[i,2],self.poses[i][side][idx,2]-.04)
        for i in (69,120):
            self.assertGreater(ball[i,2],self.poses[i]["R"][10,2])

    def test_tower_projection(self):
        # Pixel observations in the 592 x 1280 source (not the preview).
        for i,high,low in [(90,[254,609],[250,631]),(91,[254,609],[250,631]),
                           (92,[241,612],[235,635]),(93,[234,617],[227,638]),
                           (94,[231,622],[222,643]),(95,[234,626],[224,647]),
                           (96,[239,631],[227,651]),(97,[239,631],[227,651]),
                           (98,[239,639],[230,656])]:
            frame = self.clip.frames[i].model_dump()
            path = frame["strings"][0]
            self.assertEqual([k for k in path if isinstance(k,str)],["R10","Y0","L7","R7","Y0"])
            p = np.array([calibration.anchor(frame,k) for k in path])
            np.testing.assert_array_equal(p[[3,5]],p[[9,10]])
            xy = self.origin[i]+p[:,:2]*[338,-338]
            self.assertLess(np.linalg.norm(xy[3]-high),4)
            self.assertLess(np.linalg.norm(xy[5]-low),4)
            # The two inner diagonals cross in projection only.
            a,b,c,d = p[[2,3,5,6]]
            u,v = np.linalg.solve(np.stack([b-a,c-d],axis=1)[:2],(c-a)[:2])
            self.assertTrue(0<u<1 and 0<v<1)
            self.assertGreater(abs((a+u*(b-a)-c-v*(d-c))[2]),.001)
        self.assertNotIn("L7",self.clip.frames[99].strings[0])

    def test_triangle_and_tower_interpolation(self):
        import shutil
        if not shutil.which("node"):
            self.skipTest("Node required for viewer samples")
        times = [3.05,4.36]+[start+k/240 for start,count in ((3,65),(4.3,17))
                             for k in range(count)]
        rows = player_checks(self.clip.model_dump()["frames"],self.spec,times)
        for row in rows:
            self.assertTrue(row["passed"],row)
            self.assertAlmostEqual(row["length"],1.16,delta=.00001)
        self.assertEqual(rows[1]["between"],[130,131])
        self.assertLess(max(*rows[1]["edges"],rows[1]["extra"]),2)

    def test_rig_and_clearance(self):
        visibility = [set() for _ in self.poses]
        for start,stop,side in self.spec["behind"]:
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
                body = pose["body"]
                across = calibration.normalize(body[5]-body[6])
                forward = calibration.normalize(np.cross(body[11]+body[12],across))
                arms = np.linspace(body[7:9],body[9:11],32)
                gap = (arms@across/.249)**2+(arms@forward/.173)**2
                self.assertGreater(gap.min(),1,(i,u))

    def test_one_cord(self):
        for f in self.clip.frames:
            self.assertEqual(f.phase,["normal"])
            self.assertEqual(f.wound,[0.])
            self.assertEqual(len(f.strings),1)
            self.assertEqual((f.strings[0][0],f.strings[0][-1]),("R10","Y0"))
            self.assertAlmostEqual(f.cord_length(0),self.spec["cordLength"],delta=.00001)
        invalid = self.clip.model_dump()
        invalid["frames"][46]["strings"][0].insert(2,(.4,-.4,.6))
        with self.assertRaisesRegex(ValueError,"总长不守恒"):
            Motion.model_validate(invalid)
        invalid = self.clip.model_dump()
        path = invalid["frames"][47]["strings"][0]
        i,j = path.index("Y0"),path.index("L7")
        path[i],path[j] = path[j],path[i]
        with self.assertRaisesRegex(ValueError,"接触顺序跳变"):
            Motion.model_validate(invalid)

    def test_arm_transfer(self):
        frames = self.clip.model_dump()["frames"]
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
            self.assertTrue(np.array_equal(p[hit],p[-1]))
            v = calibration.normalize(p[hit]-p[0])
            deviations.append(np.linalg.norm(np.cross(p[[12,15]]-p[0],v),axis=1).max())
        self.assertGreater(deviations[0],deviations[1])
        self.assertGreater(deviations[1],.01)
        self.assertLess(deviations[2],.00002)
        # Check the moving strand against the tapered left forearm.
        for i in range(43,48):
            for u in np.arange(8)/8:
                p = cord(i)*(1-u)+cord(i+1)*u
                body = self.poses[i]["body"]*(1-u)+self.poses[i+1]["body"]*u
                arm = np.linspace(body[7],body[9],61)
                points = np.linspace(p[:hit],p[1:hit+1],12).reshape(-1,3)
                distances = np.linalg.norm(arm[:,None]-points,axis=2)
                self.assertGreater((distances.min(1)-np.linspace(.055,.033,61)).min(),.0027)

