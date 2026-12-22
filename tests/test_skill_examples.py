"""Check skill routing, links and examples against the live authoring contracts."""
import json
import re
import shlex
import unittest

from copycat.analysis.calibration_spec import CalibrationSpec, ElbowWrap, FreehandSpec, NeckWrap, RouteKey
from copycat.analysis.draft import Reading
from copycat.analysis.project import Assignment, LineRule, resolve
from copycat.analysis.timeline import Timeline, compile_timeline
from copycat.analysis.window import inspect_calibration
from copycat.editing import Patch, patch_data
from copycat.motion import DIVISIONS, ROOT
from copycat.physics.axle import AxlePlan
from yoyo import parser


SKILL = ROOT/"skills"/"yoyo-analysis"


def examples(page):
    text = (SKILL/"references"/(page+".md")).read_text("utf8")
    return [json.loads(raw) for raw in re.findall(r"```json\s+(.*?)```", text, re.S)]


def encode(data):
    return json.dumps(data, ensure_ascii=False).encode()


class SkillExamples(unittest.TestCase):
    def test_capability_matrix_matches_manifest(self):
        text = (SKILL/"SKILL.md").read_text("utf8")
        matrix = text.split("## 能力矩阵", 1)[1].split("| 任务 |", 1)[0]
        rows = re.findall(r"^\| `([\w: ]+)` \| ([^|\n]+) \|", matrix, re.M)
        expected = {}
        for division, spec in DIVISIONS.items():
            keys = [f"calibrationMode: {spec['calibrationMode']}"]
            keys.extend(k for k in ("looping", "freeEnd", "counterweight") if spec.get(k))
            for key in keys:
                expected.setdefault(key, []).append(division)
        self.assertCountEqual(rows, [(key, "、".join(names)) for key, names in expected.items()])

    def test_counterweight_exclusions_match_plan(self):
        text = (SKILL/"references"/"CALIBRATION.md").read_text("utf8")
        section = text.split("### 配重字段边界", 1)[1].split("\n#", 1)[0]
        labels = re.findall(r"^\| ([^|]+) \|", section, re.M)
        fields = re.findall(r"`(\w+)`", " ".join(labels))
        self.assertCountEqual(fields, CalibrationSpec.model_fields.keys() - FreehandSpec.model_fields.keys())

    def test_workflow_commands(self):
        cli = parser()
        for page in SKILL.rglob("*.md"):
            for line in page.read_text("utf8").splitlines():
                if not line.startswith("node yoyo.mjs "):
                    continue
                args = shlex.split(line)[2:]
                with self.subTest(page=page.name, command=args[0]):
                    if args[0] not in {"scratch", "observe", "diagnose", "review", "quality"}:
                        cli.parse_args(args)
                    if args[0] in {"scratch", "models", "observe", "validate-calibration", "analyze",
                                   "validate", "summarize", "inspect", "review", "diagnose"}:
                        self.assertEqual(page.name, "SKILL.md")

    def test_skill_reference_links(self):
        pages = {p.resolve(): p.read_text("utf8") for p in SKILL.rglob("*.md")}
        for source in [*pages, ROOT/"README.md", *(ROOT/"docs").glob("*.md")]:
            for link in re.findall(r"\]\(([^)]+)\)", source.read_text("utf8")):
                if source not in pages and "yoyo-analysis/" not in link:
                    continue
                name, _, anchor = link.partition("#")
                target = (source.parent/name).resolve() if name else source
                with self.subTest(source=source.name, link=link):
                    self.assertTrue(target in pages, f"Unknown skill page: {target}")
                    if anchor:
                        headings = re.findall(r"^#+ (.+)$", pages[target], re.M)
                        self.assertIn(anchor, [h.lower().replace(".", "").replace(" ", "-") for h in headings])

    def test_axle_turn_and_holds(self):
        example, = examples("AXLE")
        track = AxlePlan.model_validate(example["axle"]).track(28)
        self.assertEqual(track[0], track[15])
        self.assertLess(track[15][0], track[19][0])
        self.assertLess(track[19][0], track[23][0])
        self.assertEqual(track[23], track[27])

    def test_observation_patch_through_both_hypotheses(self):
        patch, *_ = examples("EDITING")
        source, constraints = examples("CANDIDATES")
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

    def test_editing_examples(self):
        _, timeline, edits, step = examples("EDITING")
        for patch in (dict(timeline, operations=edits), step):
            Patch.model_validate(dict(patch, baseSha256="a"*64))
        operation = Patch.model_validate(dict(timeline, baseSha256="a"*64)).operations[0]
        self.assertEqual(compile_timeline(operation)[-1]["nodes"], ["R10", "Y0"])

    def test_line_evidence_references_observed_lines(self):
        row, case, rules = examples("LINE_EVIDENCE")
        reading = Reading.model_validate(row)
        assignment = Assignment.model_validate(case["assignments"][0])
        for mark in [assignment, *map(LineRule.model_validate, rules["lines"])]:
            self.assertEqual(mark.frame, reading.frame)
            self.assertIn(mark.line, reading.lines)

    def test_layered_routes_and_release(self):
        tied, body, free_end, freehand = examples("CALIBRATION")
        wraps = body["bodyWraps"]
        self.assertEqual(NeckWrap.model_validate(wraps["nape"]).entry,"R")
        self.assertEqual(ElbowWrap.model_validate(wraps["sleeve"]).entry,"back")
        rows = compile_timeline(Timeline.model_validate(tied))
        self.assertEqual(rows[1]["ids"],["tie","index","end"])
        self.assertEqual(rows[-2]["nodes"][1]["type"],"releaseGuide")
        self.assertEqual(rows[-1]["nodes"],["R10","Y0"])
        self.assertTrue(DIVISIONS[free_end["division"]]["freeEnd"])
        routes = [RouteKey.model_validate(r) for r in free_end["routes"]]
        self.assertEqual([r.startFrame for r in routes if r.nodes[-1] == "FREE"], [9, 12])
        first, released, caught = compile_timeline(Timeline.model_validate(freehand))
        self.assertEqual(first["nodes"][0],"CW")
        self.assertEqual(released["ids"],["weight","mount","left","end"])
        self.assertEqual(caught["ids"],["weight","catch","mount","left","end"])
        self.assertEqual(first["nodes"],caught["nodes"])
