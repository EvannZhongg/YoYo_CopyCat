"""Check the skill's editable JSON examples against the live authoring contracts."""
import json
import re
import unittest

from copycat.analysis.calibration_spec import ElbowWrap, NeckWrap
from copycat.analysis.project import resolve
from copycat.analysis.timeline import Timeline, compile_timeline
from copycat.analysis.window import inspect_calibration
from copycat.editing import patch_data
from copycat.motion import ROOT
from copycat.physics.axle import AxlePlan


def examples(page):
    text = (ROOT/"skills"/"yoyo-analysis"/"references"/(page+".md")).read_text("utf8")
    return [json.loads(raw) for raw in re.findall(r"```json\s+(.*?)```", text, re.S)]


def encode(data):
    return json.dumps(data, ensure_ascii=False).encode()


class SkillExamples(unittest.TestCase):
    def test_axle_turn_and_holds(self):
        example, = examples("AXLE")
        track = AxlePlan.model_validate(example["axle"]).track(28)
        self.assertEqual(track[0], track[15])
        self.assertLess(track[15][0], track[19][0])
        self.assertLess(track[19][0], track[23][0])
        self.assertEqual(track[23], track[27])

    def test_observation_patch_through_both_hypotheses(self):
        patch, source, constraints = examples("CANDIDATES")
        clock = dict(sha256="a"*64, fps=30)
        blank = encode(dict(**clock, observations=[
            dict(frame=i,status="pending",lines={}) for i in range(3)]))
        patch["baseSha256"] = inspect_calibration(blank)["baseSha256"]
        reviewed = encode(patch_data(blank, patch))
        summary = inspect_calibration(reviewed)
        self.assertEqual(summary["pending"], [])
        self.assertNotEqual(summary["baseSha256"], patch["baseSha256"])
        source["observationsSha256"] = summary["baseSha256"]
        candidates = dict(**clock, division=source["division"],source="estimate",
                          gripJoints=["R10","L7"], exposureFrames=[0,1,2], reviewQueue=[],
                          tracks=[dict(ball=0,samples=[[300,400,.9]]*3)], gripConfidence=[[1,1]]*3,
                          grips=[[i,228,340,449,310] for i in range(3)])
        files = dict(observations=reviewed,hypotheses=encode(source),
                     constraints=encode(constraints),candidates=encode(candidates))
        for case, route in (("free", ["R10","Y0"]), ("pickup", ["R10","L7","Y0"])):
            with self.subTest(case=case):
                _, plan = resolve(files,case)
                self.assertEqual(plan.rope.routes[1],route)
                self.assertEqual(plan.rope.routes[2],["R10","Y0"])
                self.assertFalse(plan.fit_observations[1]["lines"])
        with self.assertRaisesRegex(ValueError,"摘要"):
            resolve(dict(files,observations=blank))

    def test_named_visits_and_release_in_both_timelines(self):
        tied, body = examples("CALIBRATION")
        wraps = body["bodyWraps"]
        self.assertEqual(NeckWrap.model_validate(wraps["nape"]).entry,"R")
        self.assertEqual(ElbowWrap.model_validate(wraps["sleeve"]).entry,"back")
        rows = compile_timeline(Timeline.model_validate(tied))
        self.assertEqual(rows[1]["ids"],["tie","index","end"])
        self.assertEqual(rows[-2]["nodes"][1]["type"],"releaseGuide")
        self.assertEqual(rows[-1]["nodes"],["R10","Y0"])
        freehand, = examples("FREEHAND")
        first, released, caught = compile_timeline(Timeline.model_validate(freehand))
        self.assertEqual(first["nodes"][0],"CW")
        self.assertEqual(released["ids"],["weight","mount","left","end"])
        self.assertEqual(caught["ids"],["weight","catch","mount","left","end"])
        self.assertEqual(first["nodes"],caught["nodes"])
