import hashlib
import json
import unittest

from copycat.analysis.project import Project, resolve, revise
from copycat.analysis.window import inspect_calibration
from copycat.checks.review import observation_digest


def encode(value):
    return json.dumps(value,ensure_ascii=False).encode()


class ExplanationBranches(unittest.TestCase):
    def setUp(self):
        self.ledger = dict(sha256="a"*64, fps=30, observations=[
            dict(frame=i,status="visible",lines=dict(short=[[1,2],[4,5]],long=[[3,4],[7,8]]),
                 masks=[],balls=[[30+i,60,.8]],note="右侧可见折线") for i in range(4)])
        self.rules = dict(pixelsPerMeter=400,tracks=[dict(cordLength=1.1)],limitPx=5,limits=[[2,3]],
                          lines=[dict(frame=1,line="short",use="review")])
        self.branch = dict(evidence="食指处有折返",edits=[
            dict(op="setTimeline",cord=0,start=1,end=2,visits=[
                dict(id="tie",ref="R10"),dict(id="index",ref="L7"),dict(id="end",ref="Y0")])],
            assignments=[dict(cord=0,frame=1,line="short",between=["index","end"],evidence="折返后出线")])
        self.source = dict(version="yoyo-calibration/2",division="1A",name="分支测试",
            observationsSha256=hashlib.sha256(encode(self.ledger)).hexdigest(),
            grips=[[0,10,20,30,40]],depth=[dict(frame=0,shoulderYawDeg=0,rightZ=.1,leftZ=.2,ballZ=[.2])],
            steps=[dict(startFrame=0,title="起手",note="看出线口")],
            tracks=[dict(axle=dict(axis=[0,0,1],turns=[],evidence="球面近圆"),
                timeline=dict(start=0,end=3,visits=[dict(id="tie",ref="R10"),dict(id="end",ref="Y0")]))],
            cases=dict(free=dict(evidence="可能只是交叉"),pickup=self.branch))

    def files(self):
        return dict(observations=encode(self.ledger),hypotheses=encode(self.source),
                    constraints=encode(self.rules))

    def test_same_exposure_two_explanations_and_independent_holdout(self):
        files = self.files()
        with self.assertRaisesRegex(ValueError,"--hypothesis"):
            resolve(files)
        _, a = resolve(files,"free")
        data, b = resolve(files,"pickup")
        self.assertEqual(a.ropes[0].routes[1],["R10","Y0"])
        self.assertEqual(b.ropes[0].routes[1],["R10","L7","Y0"])
        self.assertEqual(a.ropes[0].routes[3],b.ropes[0].routes[3])
        self.assertEqual(a.provenance["sourceSha256"],b.provenance["sourceSha256"])
        self.assertNotEqual(a.provenance["calibrationSha256"],b.provenance["calibrationSha256"])
        self.assertEqual(observation_digest(a,assignments=False),observation_digest(b,assignments=False))
        self.assertNotEqual(observation_digest(a),observation_digest(b))
        self.assertEqual(b["observations"][1]["lineHints"][0]["span"],1)
        self.assertEqual(b["observations"][2]["limit"],3)
        self.assertEqual(a.ropes[0].fit_observations[1]["lines"],b.ropes[0].fit_observations[1]["lines"])
        self.assertEqual(b.ropes[0].fit_observations[1]["lines"],[[[3,4],[7,8]]])
        self.assertEqual(files,self.files())
        view = inspect_calibration(data,"1:1",project=b)
        self.assertEqual(view["observations"],self.ledger["observations"][1:2])
        self.assertEqual(view["lineRules"][0]["line"],"short")
        self.assertEqual(view["lineRules"][0]["between"],["index","end"])
        with self.assertRaisesRegex(ValueError,"摘要"):
            inspect_calibration(data,"1:1",project=b,report=a.provenance)

    def test_hypothesis_patch_never_changes_other_case_or_observations(self):
        files = self.files()
        _, plan = resolve(files,"pickup")
        patch = dict(version="yoyo-patch/2",baseSha256=plan.provenance["calibrationSha256"],
                     operations=[dict(op="setSupport",cord=0,start=1,end=1,id="index",
                         support=dict(type="support",joint="L7",along=.5,side="front",layer=0,evidence="近侧"))])
        updated, _, _ = revise(files,patch,"pickup")
        for key in ("observations","constraints"):
            self.assertEqual(updated[key],files[key])
        self.assertEqual(resolve(updated,"free")[0],resolve(files,"free")[0])
        self.assertEqual(resolve(updated,"pickup")[1].ropes[0].supports[1][0]["along"],.5)
        for inputs, key in ((files,"free"),(updated,"pickup")):
            with self.assertRaisesRegex(ValueError,"摘要"):
                revise(inputs,patch,key)
        patch["operations"] = [dict(op="setTracks",cord=0,ball=[[1,0,0,0]])]
        with self.assertRaisesRegex(ValueError,"直接观测"):
            revise(files,patch,"pickup")

    def test_unselected_candidates_are_preserved_without_affecting_plan(self):
        files = self.files()
        candidates = dict(sha256="a"*64,fps=30,source="estimate",division="1A",
            exposureFrames=[0,1,2,3],gripJoints=["R10","L7"],
            grips=[[i,10,20,30,40] for i in range(4)],gripConfidence=[[1,1]]*4,
            tracks=[dict(ball=0,samples=[[10,30,.8]]*4)],reviewQueue=[])
        files["candidates"] = encode(candidates)
        with_extra = resolve(files,"free")[1].provenance
        _, without = resolve(self.files(),"free")
        self.assertEqual(with_extra,without.provenance)
        patch = dict(version="yoyo-patch/2",baseSha256=with_extra["calibrationSha256"],
                     operations=[dict(op="updateStep",index=0,title="改标题")])
        updated, _, _ = revise(files,patch,"free")
        self.assertEqual(updated["candidates"],files["candidates"])

    def test_stale_names_duplicate_rules_and_mixed_fields(self):
        self.rules["tracks"][0]["straightSpans"] = [dict(start=1,end=2,between=["index","end"],
                                             evidence="出线清晰",hypothesis="pickup")]
        self.assertEqual(resolve(self.files(),"pickup")[1].ropes[0].straight,{1:{1},2:{1}})
        self.assertEqual(resolve(self.files(),"free")[1].ropes[0].straight,{})
        for change in (dict(line="missing"), dict(between=["tie","end"]), dict(frame=3)):
            mark = self.branch["assignments"][0]
            self.branch["assignments"] = [mark | change]
            with self.assertRaisesRegex(ValueError,"帧"):
                resolve(self.files(),"pickup")
            self.branch["assignments"] = [mark]
        self.rules["lines"] *= 2
        with self.assertRaisesRegex(ValueError,"重复"):
            resolve(self.files(),"pickup")
        self.rules["lines"] = []
        self.ledger["observations"][1]["lineHints"] = []
        with self.assertRaisesRegex(ValueError,"摘要"):
            resolve(self.files(),"free")
        self.source["observationsSha256"] = hashlib.sha256(encode(self.ledger)).hexdigest()
        with self.assertRaisesRegex(ValueError,"lineHints"):
            resolve(self.files(),"free")

    def test_public_schema_and_api(self):
        import server
        self.assertEqual(server.calibration_schema(),Project.model_json_schema())
        self.assertEqual(set(server.calibration_schema()["required"]),
                         {"observations","hypotheses","constraints"})
        Project.model_validate(dict(observations=self.ledger,hypotheses=self.source,constraints=self.rules))
