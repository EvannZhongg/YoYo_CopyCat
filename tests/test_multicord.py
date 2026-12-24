"""Agent workflow and shared contact physics, independent of video inference."""
import hashlib
import json
import unittest

import numpy as np

from copycat.analysis.project import resolve, revise
from copycat.analysis.window import inspect_calibration
from copycat.checks.linecheck import check_frames, enforce
from copycat.checks.review import line_annotation, observation_digest
from copycat.physics.cord import anchor, arc, interlock
from copycat.physics.strands import contacts, solve_strands


def encode(value):
    return json.dumps(value).encode()


def files():
    ledger = dict(sha256="a"*64,fps=30,observations=[
        dict(frame=i,status="visible",masks=[],balls=[[100,100,1],None],
             lines={"left":[[0,100],[100,100]],"right":[[200,0],[200,100]]})
        for i in range(3)])
    tracks = [dict(axle=dict(axis=[0,0,1],turns=[],evidence="cups"),
                   timeline=dict(start=0,end=2,visits=[dict(id="tie",ref=tie),dict(id="end",ref=f"Y{k}")]))
              for k,tie in enumerate(("R10","L10"))]
    case = dict(evidence="visible strands",assignments=[
        dict(frame=i,line=line,cord=k,between=["tie","end"],evidence="direct")
        for i in range(3) for k,line in enumerate(("left","right"))])
    src = dict(version="yoyo-calibration/2",division="3A",name="trial",
               observationsSha256=hashlib.sha256(encode(ledger)).hexdigest(),tracks=tracks,
               steps=[dict(startFrame=0,title="start",note="test")],
               depth=[dict(frame=0,shoulderYawDeg=0,rightZ=0,leftZ=0,ballZ=[0,0])],
               cases={"main":case,"alt":case},selected="main",takeCandidates=["ball","grips"])
    rules = dict(pixelsPerMeter=100,tracks=[dict(cordLength=1.),dict(cordLength=1.1)],
                 lines=[dict(frame=0,line="right",use="review")],limitPx=2,paired=[[0,1]])
    estimates = dict(sha256=ledger["sha256"],fps=30,division="3A",source="estimate",
                     tracks=[dict(ball=k,samples=[[x,100,.8]]*3) for k,x in enumerate((99,200))],
                     gripJoints=["R10","L10"],grips=[[i,0,100,200,0] for i in range(3)],
                     exposureFrames=[0,1,2],gripConfidence=[[1,1]]*3,reviewQueue=[])
    return dict(observations=encode(ledger),hypotheses=encode(src),constraints=encode(rules),
                candidates=encode(estimates))


class ProjectTests(unittest.TestCase):
    def test_second_track_projection_holdout_and_assignment(self):
        data,spec = resolve(files())
        a,b = spec.ropes
        self.assertEqual(a["ball"][0],[100,100,1])
        self.assertEqual(b["ball"][0],[200,100,.8])
        self.assertFalse(b.fit_observations[0]["lines"])
        self.assertEqual(len(a.fit_observations[0]["lines"]),1)
        view = inspect_calibration(data,"0:1",project=spec)
        self.assertEqual(view["tracks"][1]["timeline"][0]["visits"][-1]["ref"],"Y1")
        self.assertEqual(view["lineRules"][1]["cord"],1)
        self.assertEqual(view["candidates"]["frames"][0]["tracks"][1]["sample"],[200,100,.8])
        frame = dict(t=0,R=[[0.,0.,0.]]*21,L=[[3.,1.,0.]]*21,balls=[[1.,0.,0.],[3.,0.,0.]],
                     strings=[["R10","Y0"],["L10","Y1"]])
        frames = [dict(frame,L=[[2.,1.,0.]]*21),frame,frame]
        enforce(frames,spec)
        rows = check_frames(frames,spec)
        self.assertEqual([r["passed"] for r in rows],[False,True,True])
        self.assertEqual(rows[1]["edges"],[0.,0.])
        self.assertEqual(rows[0]["lineEvidence"][1]["cord"],1)
        row = dict(cord=1,between=[0,1],fraction=.5)
        line_annotation(spec)(row,np.array([[3.,1.,0.],[3.,0.,0.]]),[3.,0.,0.])
        self.assertEqual(row["pixels"],[[200,0],[200,100]])
        self.assertTrue(row["pathPassed"])

    def test_branch_edit_rebinds_only_one_cord(self):
        docs = files()
        src = json.loads(docs["hypotheses"])
        src["cases"]["main"]["assignments"][3].update(between=["mount","end"])
        src["cases"]["main"]["edits"] = [dict(op="setTimeline",cord=1,start=0,end=2,
            visits=src["tracks"][1]["timeline"]["visits"],events=[
                dict(frame=1,action="pickup",id="mount",ref="Y0",between=["tie","end"]),
                dict(frame=2,action="release",id="mount")])]
        src["cases"]["main"]["crossMounts"] = [dict(start=1,end=1,evidence="contact")]
        docs["hypotheses"] = encode(src)
        _,spec = resolve(docs)
        self.assertEqual(spec["observations"][1]["lineHints"][1]["span"],1)
        edits = dict(version="yoyo-patch/2",baseSha256=spec.provenance["calibrationSha256"],
                     operations=[dict(op="setTracks",cord=1,ball=[[1,205,105,0]])])
        updated,before,after = revise(docs,edits,None)
        self.assertEqual(before["tracks"][0],after["tracks"][0])
        self.assertEqual(after["tracks"][1]["ball"][1],[205,105,0])
        self.assertEqual(resolve(updated,"alt")[0],resolve(docs,"alt")[0])
        for k in (0,2):
            edits["operations"][0]["cord"] = k
            with self.assertRaises(ValueError):
                revise(docs,edits,None)

    def test_projection_depends_on_owner_but_not_span(self):
        _,spec = resolve(files())
        hint = spec["observations"][0]["lineHints"][0]
        baseline = observation_digest(spec,assignments=False)
        del hint["span"]
        self.assertEqual(baseline,observation_digest(spec,assignments=False))
        hint["cord"] = 1
        self.assertNotEqual(baseline,observation_digest(spec,assignments=False))

    def test_invalid_bindings_and_cardinality(self):
        for change in (lambda h:h["tracks"].pop(),lambda h:h["depth"][0]["ballZ"].pop(),
                       lambda h:h["cases"]["main"]["assignments"].pop(),
                       lambda h:h["cases"]["main"]["assignments"][1].update(cord=2),
                       lambda h:h["tracks"][1]["timeline"]["visits"][-1].update(ref="Y0")):
            docs = files()
            src = json.loads(docs["hypotheses"])
            change(src)
            with self.assertRaises(ValueError):
                resolve(dict(docs,hypotheses=encode(src)))


class StrandConstraints(unittest.TestCase):
    def test_self_and_pair_interior_crossings(self):
        for paths in ([[[-1,-1,0],[1.,1,0],[-1.,1.,0],[1,-1,0]]],
                      [[[-1.,0,0],[0.,0,0],[1.,0,0]],[[0,-1.,0],[0,0.,0],[0,1.,0]]]):
            ends = [(p[0],p[-1]) for p in paths]
            self.assertTrue(list(contacts(list(map(np.asarray,paths)))))
            solve_strands(dict(strings=paths),[10]*len(paths),True)
            self.assertFalse(list(contacts(list(map(np.asarray,paths)))))
            self.assertEqual(ends,[(p[0],p[-1]) for p in paths])
            if len(paths)==2:
                self.assertLess(paths[0][1][2]*paths[1][1][2],0.)

    def test_pinned_crossing_remains_reportable(self):
        paths = [[[-1,0,0],[1,0,0]],[[0,-1,0],[0,1,0]]]
        solve_strands(dict(strings=paths),[2,2],False)
        hit, = contacts(paths)
        self.assertEqual(hit[:6],(0,1,0,0,.5,.5))

    def test_rigid_throat_is_reachable_by_both_cords(self):
        frame = dict(R=[[0,0,0]]*10+[[-.2,0,.4]],L=[[0,0,0]]*10+[[.2,0,.4]],
                     balls=[[-.2,-.45,.4],[.2,-.45,.4]],
                     strings=[["R10",[0.,-.2,.4],"Y0"],["L10",[0.,-.2,.4],"Y1"]])
        interlock(frame,[([1,1],"R")])
        def paths():
            return [np.array([anchor(frame,key) for key in path]) for path in frame["strings"]]
        a,b = paths()
        self.assertGreater(arc(a)[-1],.58)
        solve_strands(frame,[.58,.7],True,folds_only=True)
        x,y = paths()
        self.assertLess(arc(x)[-1],.580001)
        self.assertLess(arc(y)[-1],.7)
        self.assertGreater(arc(y)[-1],arc(b)[-1])
        np.testing.assert_allclose(x[1:-1]-a[1:-1],y[1:-1]-b[1:-1],atol=1e-8)

    def test_fixed_lengths_and_no_inter_path_edge(self):
        paths = [[[-1.,0.,0.],[0.,.1,0.],[1.,0.,0.]],[[0.,-1.,0.],[0.,.1,0.],[.1,1.,0.]]]
        budgets = [arc(np.array(p))[-1] for p in paths]
        solve_strands(dict(strings=paths),budgets,False)
        self.assertFalse(list(contacts(list(map(np.asarray,paths)))))
        for p,length in zip(paths,budgets):
            self.assertAlmostEqual(arc(np.array(p))[-1],length,places=6)
