from contextlib import nullcontext
import json
import unittest
from unittest.mock import patch

import numpy as np

from copycat.analysis.analyze import PixelTracks, annotation_candidates, candidates, extract_pixels
from copycat.analysis.draft import checked_candidates, validate_ledger
from copycat.analysis.project import compile_calibration, resolve, sources
from copycat.analysis.sampling import SamplingPlan
from copycat.motion import ball_profile
from calibration_projects import layered_projects


class CandidateTracks(unittest.TestCase):
    def test_red_cup_on_either_side_of_hue_seam(self):
        points = np.zeros((133,2))
        points[[100,121]] = [[30,55],[130,55]]
        previous = np.zeros((120,160),np.uint8)
        diameter = ball_profile("1A")["diameter"]/1000
        for bgr in [(100,85,230),(80,90,230),(44,36,110)]:
            with self.subTest(bgr=bgr):
                image = np.zeros((120,160,3),np.uint8)
                image[51:67,47:63] = bgr
                image[51:67,98:114] = (105,145,230)  # moving skin
                image[5:35,90:150] = bgr  # large logo
                found,_ = candidates(image,previous,points,120,diameter)
                self.assertTrue(found)
                self.assertGreater(found[0][0],.4)
                self.assertLess(np.linalg.norm(found[0][1]-[55,59]),4)
                self.assertFalse(any(p[0]>90 for _,p in found))

    def test_duplicate_exposures_keep_their_frames_and_share_positions(self):
        plan = SamplingPlan(60, 6, 2)
        samples = [np.full((64,64,3), value, np.uint8) for value in (0,0,255)]
        points = np.zeros((3,133,2))
        points[:,5,0] = 30
        points[:,122,0] = [10,11,12]  # R10
        points[:,98,1] = [20,21,22]   # L7
        scores = np.ones((3,133))
        scores[2,98] = .2
        detections = [(q,np.array([x,30.])) for q,x in [(.8,10.),(.55,50.)]]
        saved = []
        with (patch("copycat.analysis.analyze.open_video", return_value=nullcontext((plan,iter(samples)))),
              patch("copycat.analysis.analyze.poses", return_value=(points,scores)),
              patch("copycat.analysis.analyze.candidates", side_effect=[([d],{}) for d in detections]) as detect):
            data = extract_pixels("sample","1A",save_frame=lambda i,im:saved.append((i,im.mean())))
        self.assertEqual(detect.call_count,2)
        self.assertEqual(saved,[(0,0),(1,0),(2,255)])
        self.assertEqual(data.times,[0,.033333,.066667])
        # Make the expected tie unambiguous, independent of the opening vote.
        data.grip = "R"
        result = annotation_candidates(data,"1A")
        self.assertEqual(result["source"],"estimate")
        self.assertEqual(result["exposureFrames"],[0,0,2])
        self.assertEqual(result["gripJoints"],["R10","L7"])
        self.assertEqual(result["tracks"],[dict(ball=0,samples=[[10,30,.8],[10,30,.8],[50,30,.55]])])
        self.assertEqual(result["grips"],[[0,10,0,0,20],[1,10,0,0,20],[2,12,0,0,21]])
        self.assertEqual(result["gripConfidence"][2],[1,0])
        self.assertEqual(result["reviewQueue"],[dict(frame=2,reasons=["Y0Low","Y0Jump","LGripLow"])])
        self.assertNotIn("weight",result)
        data.grip = "L"
        self.assertEqual(annotation_candidates(data,"1A")["gripJoints"],["R7","L10"])

    def test_dual_candidates_keep_ties_and_check_every_exposure(self):
        plan = SamplingPlan(30,3,1)
        points = np.zeros((3,133,2))
        points[:,122,0] = 12
        points[:,101,1] = 14
        data = PixelTracks(plan,points,np.ones((3,133)),[plan.time(i) for i in range(3)],
                           np.full(3,100.),[(np.zeros((3,2)),np.ones(3)),
                               (np.array([[20,30],[20,30],[90,60]]),np.array([.9,.9,0.]))],
                           None,[],[0,0,2])
        ledger = dict(sha256="a"*64,fps=30,observations=[
            dict(frame=i,status="pending",lines={}) for i in range(3)])
        for division in ("2A","3A"):
            result = dict(sha256="a"*64,fps=30,**annotation_candidates(data,division))
            checked_candidates(ledger,result)
            self.assertEqual(result["gripJoints"],["R10","L10"])
            self.assertEqual(result["grips"][1],[1,12,0,0,14])
            self.assertEqual(result["reviewQueue"],[dict(frame=2,reasons=["Y1Low","Y1Jump"])])
        a,b = result["tracks"]
        self.assertEqual(b,dict(ball=1,samples=[[20,30,.9],[20,30,.9],[90,60,0]]))
        for tracks in ([a],[b,a],[a,a],[a,dict(b,samples=b["samples"][:2])],
                       [a,dict(b,samples=[[20,30,1]]+b["samples"][1:])]):
            with self.subTest(tracks=tracks), self.assertRaises(ValueError):
                checked_candidates(ledger, dict(result,tracks=tracks))
        with self.assertRaisesRegex(ValueError,"握点"):
            checked_candidates(ledger, dict(result,gripJoints=["R10","L7"]))

    def test_estimated_weight_keeps_a_zero_score(self):
        plan = SamplingPlan(30,3,1)
        points = np.zeros((3,133,2))
        points[:,119,0] = 12
        points[:,98,1] = 14
        data = PixelTracks(plan,points,np.ones((3,133)),[plan.time(i) for i in range(3)],
                           np.full(3,100.),[(np.zeros((3,2)),np.ones(3)),
                                           (np.array([[10,20],[90,60],[20,30]]),np.array([.9,.55,.85]))],
                           "L",[],[0,1,2])
        result = annotation_candidates(data,"5A")
        self.assertEqual(result["gripJoints"],["R7","L7"])
        self.assertEqual(result["grips"][1],[1,12,0,0,14])
        self.assertEqual(result["weight"],[[10,20,.9],[15,25,0],[20,30,.85]])
        self.assertEqual(result["reviewQueue"],[dict(frame=1,reasons=["weightLow"])])


class DraftCompilation(unittest.TestCase):
    def setUp(self):
        self.ledger = dict(sha256="a"*64,fps=30,
                           observations=[dict(frame=i,status="uncertain",lines={}) for i in range(3)])
        self.plan = dict(division="1A", name="trial", observationsSha256="a"*64,
                         cases=dict(main=dict(evidence="左手托绳")),
                         axle=dict(axis=[0,0,1], turns=[], evidence="正面"),
                         depth=[dict(frame=0,shoulderYawDeg=0,rightZ=.2,leftZ=.1,ballZ=[.3])],
                         steps=[dict(startFrame=0,title="搭指",note="看左手")],
                         takeCandidates=["ball","grips"],
                         timeline=dict(start=0,end=2,
                                       visits=[dict(id="tie",ref="R10"),dict(id="end",ref="Y0")],
                                       events=[dict(action="pickup",frame=1,id="left",ref="L7",
                                                    between=["tie","end"])]))
        self.candidates = dict(sha256="a"*64, fps=30, source="estimate", division="1A",
                               exposureFrames=[0,1,1], gripJoints=["R10","L7"],
                               grips=[[i,10,20,30,40] for i in range(3)], gripConfidence=[[1,1]]*3,
                               tracks=[dict(ball=0,samples=[[10,30,.8],[15,45,0],[15,45,0]])],
                               reviewQueue=[dict(frame=1,reasons=["Y0Low"])])

    def compile(self, plan, candidates=None):
        plan = dict(plan,version="yoyo-calibration/2")
        plan["tracks"] = [{k:plan.pop(k) for k in ("ball","timeline","axle","routes") if k in plan}]
        rules = dict(pixelsPerMeter=400, tracks=[dict(cordLength=1.2)])
        return compile_calibration(self.ledger,plan,rules,candidates)[1]

    def test_pending_can_be_inspected_but_never_exported(self):
        self.ledger["observations"][0]["status"] = "pending"
        validate_ledger(self.ledger)
        with self.assertRaisesRegex(ValueError,"pending"):
            self.compile(self.plan,self.candidates)
        self.ledger["observations"][0]["lines"] = {"s":[[10,10],[20,20]]}
        with self.assertRaises(ValueError):
            validate_ledger(self.ledger)
        with self.assertRaises(ValueError):
            validate_ledger(self.ledger | dict(observations=self.ledger["observations"][1:]))

    def test_explicit_selection_and_sparse_correction_preserve_scores(self):
        plan = self.plan | dict(ball=[[1,15,48,.6]], grips=[[2,13,23,33,43]])
        result = self.compile(plan,self.candidates)
        self.assertEqual(result["tracks"][0]["ball"], [[10,30,.8],[15,48,.6],[15,45,0]])
        self.assertEqual(result["grips"][2],[2,13,23,33,43])
        self.assertEqual(self.candidates["tracks"][0]["samples"][1],[15,45,0])
        self.assertEqual(result["tracks"][0]["routes"][1],dict(startFrame=1, nodes=["R10","L7","Y0"],ids=["tie","left","end"]))
        self.assertNotIn("timeline",result)
        self.assertNotIn("takeCandidates",result)
        self.assertNotIn("source",result)
        for changes in [dict(grips=[[0,1,2,3,4],[0,5,6,7,8]]),dict(ball=[[1,1,0,.2],[0,1,0,.5]]),
                        dict(ball=[[3,1,2,1]]),dict(ball=[[0,10,30]]),dict(ball=[[0,10,30,2]]),
                        dict(takeCandidates=["ball","ball"]),dict(takeCandidates=[]),
                        dict(takeCandidates=["weight"]),dict(sha256="b"*64),dict(routes=[]),
                        dict(timeline=self.plan["timeline"] | dict(end=1))]:
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                self.compile(plan | changes,self.candidates)
        with self.assertRaisesRegex(ValueError,"takeCandidates"):
            self.compile(plan)

    def test_candidate_identity_and_clock(self):
        for changes in [dict(source="agent"), dict(sha256="b"*64), dict(fps=60),
                        dict(division="2A"),dict(division="5A"),dict(weight=None),dict(weight=self.candidates["tracks"][0]["samples"]),
                        dict(gripJoints=["L7","R10"]), dict(gripConfidence=[[1,1]]),
                        dict(exposureFrames=[0,1,0]),dict(grips=[[1,1,2,3,4]]*3),
                        dict(reviewQueue=[dict(frame=2,reasons=["Y0Low"])]),
                        dict(ball=[[10,30,1]]), dict(tracks=[dict(ball=0,samples=[[0,0,-1]]*3)]),
                        dict(tracks=[dict(ball=0,samples=[[0,0,1],[1,1,1],[2,2,1]])])]:
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                checked_candidates(self.ledger,self.candidates | changes)
        with self.assertRaisesRegex(ValueError,"握点"):
            self.compile(self.plan,self.candidates | dict(gripJoints=["R7","L10"]))

    def test_freehand_and_independent_grips(self):
        extra = dict(division="5A",gripJoints=["R7","L7"],weight=[[0,0,.7],[1,0,0],[1,0,0]])
        plan = self.plan | dict(division="5A",depth=[self.plan["depth"][0] | dict(weightZ=.2)],
                                takeCandidates=["ball","weight"],grips=[[0,1,2,3,4]],weight=[[2,5,3,.9]])
        plan["timeline"]["visits"][0]["ref"] = "CW"
        result = self.compile(plan,self.candidates | extra)
        self.assertEqual(result["weight"],[[0,0,.7],[1,0,0],[5,3,.9]])
        self.assertEqual(result["grips"],[[0,1,2,3,4]])
        with self.assertRaisesRegex(ValueError,"组别"):
            self.compile(plan,self.candidates)

    def test_project_inputs_recompile_without_mutating_evidence(self):
        for path in layered_projects():
            with self.subTest(path=path):
                files = sources(path)
                for name in json.loads(files["hypotheses"])["cases"]:
                    _, plan = resolve(files,name)
                    self.assertEqual(plan["sha256"],path.name)
                    self.assertEqual(len(plan.axes),len(json.loads(files["observations"])["observations"]))
                self.assertEqual(files,sources(path))
