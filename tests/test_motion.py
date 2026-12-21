import unittest
from unittest.mock import patch
import numpy as np
from copycat.analysis import calibration
from pydantic import ValidationError
from copycat.demo import demonstration
from copycat.motion import Motion, ROOT, CATALOG, weights
from copycat.analysis.analyze import analyze, lift, chapters, tracks
from copycat.physics.collision import clearance
from copycat.physics.surface import solve_surfaces

class Protocol(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.demo = demonstration()

    def test_weights(self):
        self.assertTrue(weights().exists())

    def test_demo_phases(self):
        frames = self.demo.frames
        self.assertEqual({f.phase[0] for f in frames},{"normal","throw","return"})
        for frame in frames:
            self.assertAlmostEqual(frame.cord_length(0),.865,delta=.00001)
        obj = self.demo.model_dump()
        for i,bad in [(25,"normal"),(25,"return"),(345,"throw")]:
            old = obj["frames"][i]["phase"][0]
            obj["frames"][i]["phase"][0] = bad
            with self.assertRaises(ValidationError):
                Motion.model_validate(obj)
            obj["frames"][i]["phase"][0] = old

    def test_demo_response_isolation(self):
        from server import demo
        first = demo()
        first.headers["content-encoding"] = "gzip"
        second = demo()
        self.assertNotIn("content-encoding",second.headers)
        self.assertEqual(first.body,second.body)

    def test_protocol(self):
        for division, spec in CATALOG["divisions"].items():
            obj = self.demo.model_dump()
            obj["division"] = division
            obj["frames"] = obj["frames"][:2]
            count = spec["count"]
            for f in obj["frames"]:
                f["balls"] *= count
                f["axes"] *= count
                f["phase"] *= count
                f["wound"] *= count
                if count==2:
                    f["strings"].append(["L10","Y1"])
                elif division=="4A":
                    f["strings"] = [["R10","Y0","L7"]]
                elif division=="5A":
                    f["weight"] = [0,0,.35]
                    f["strings"] = [["CW","R9","Y0"]]
            if division in ("4A","5A"):
                for f in obj["frames"]:
                    f.pop("phase")
                    f.pop("wound")
                solve_surfaces(obj["frames"],0)
            Motion.model_validate(obj)
            obj["frames"][0]["strings"][0][-1] = "Y0" if division=="4A" else "R4"
            with self.assertRaises(ValidationError):
                Motion.model_validate(obj)

    def test_invalid(self):
        for prop,value in [("L",[]),("strings",[["R10","L8"]]),("strings",[["R10","CW","Y0"]]),
                           ("strings",[["R10","Y0"]]*3),("t",1),("balls",[[float("nan"),0,0]])]:
            obj = self.demo.model_dump()
            obj["frames"] = obj["frames"][:2]
            obj["frames"][0][prop]=value
            with self.assertRaises(ValidationError):
                Motion.model_validate(obj)

    def test_opening(self):
        # The raw tracker and opening pose assertions use this recording.
        video = ROOT/"tests"/"video_test"/"4e3a5692c7cb77df1ad0041a6aba3725.mp4"
        if not video.is_file():
            self.skipTest("Local sample absent")
        with patch("copycat.analysis.analyze.lift",wraps=lift) as solve:
            clip = analyze(video,automatic=False)
            points,_,_,spans = solve.call_args.args[:4]
        self.assertEqual(clip.source,"estimate")
        self.assertTrue(all(f.axes==[(0.,0.,1.)] for f in clip.frames))
        marks = calibration.lookup(video,"1A")
        if marks:
            targets = np.array(marks["ball"])
            xy = np.array([f.balls[0][:2] for f in clip.frames])
            projected = points[:,[5,6]].mean(1)+xy*[1,-1]*np.array(spans)[:,None]/CATALOG["rig"]["shoulders"]
            error = np.linalg.norm(projected-targets[:,:2],axis=1)
            self.assertLess(error[targets[:,2]>0].max(),30)
        for data in [clip,self.demo]:
            frames = data.model_dump()["frames"]
            # Test both recorded poses and player interpolation at 240 Hz.
            for t in np.arange(0,.10001,1/240):
                i = max(j for j,f in enumerate(frames) if f["t"]<=t)
                f,g = frames[i:i+2]
                u = (t-f["t"])/(g["t"]-f["t"])
                pose = {k:np.array(f[k])*(1-u)+np.array(g[k])*u for k in ("body","L","R","balls")}
                self.assertAlmostEqual(clearance(pose,.03574,0),pose["balls"][0,2],delta=.002)
                for e,w in [(7,9),(8,10)]:
                    forearm = np.linspace(pose["body"][e],pose["body"][w],40)
                    # Conservative elliptic torso expanded by forearm radius.
                    gap = (forearm[:,0]/.249)**2+(forearm[:,2]/.173)**2
                    self.assertGreater(gap.min(),1,(t,e,forearm[gap.argmin()]))
        self.assertEqual(clip.frames[0].t,0)
        self.assertGreater(clip.frames[0].body[10][2],.21)

    def test_source_direction_and_grip(self):
        # Reflect the input and swap pose labels, like the pose detector.
        # The ball must stay at its observed X, even when the tie changes.
        points = np.zeros((6,133,2))
        points[:,100,0], points[:,121,0] = 60,-60
        spans = np.full(6,100.)
        rays = [{} for _ in points]
        for division in ("1A","4A","5A"):
            for side,sign in (("L",1),("R",-1)):
                observations = [[], *[[(.95,np.array([sign*x,15.]))] for x in (58,55,48,31,10)]]
                paths,grip = tracks(observations,points,spans,division,rays)
                self.assertEqual(grip,side)
                self.assertEqual(len(paths),2 if division=="5A" else 1)
                np.testing.assert_allclose(paths[0][0][:,0],sign*np.array([58,58,55,48,31,10]))
        for division in ("2A","3A"):
            paths,grip = tracks([[] for _ in points],points,spans,division,rays)
            self.assertIsNone(grip)
            self.assertEqual([path[0][0,0] for path in paths],[-60,60])

    def test_division_lifting(self):
        # Deterministic image-space proxy to exercise all five constraint solvers.
        p = np.zeros((2,133,2))
        p[:,5,0],p[:,6,0]=50,-50
        p[:,7],p[:,8]=[70,38],[-70,38]
        p[:,9],p[:,10]=[35,45],[-35,45]
        p[:,11],p[:,12]=[20,130],[-20,130]
        tracks=[(np.array([[x,80],[x,75]]),[.8,.9]) for x in (15,-28)]
        for d in CATALOG["divisions"]:
            poses = lift(p,np.ones((2,133)),tracks,[100,100],[0,.04],d,"R",[{},{}])
            Motion(version="yoyo/3",division=d,name="test",fps=25,duration=.08,
                   frames=poses,steps=chapters(poses,25),source="estimate")

