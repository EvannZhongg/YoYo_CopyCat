import json
import unittest

from calibration_projects import single_plan
from copycat.checks.review import audit_supports
from copycat.checks.straight import check_straight, match_straight
from copycat.physics.surface import support_radius


def plan(lines, status="partial", route=("R10", "L7", "Y0"), **kwargs):
    return single_plan(dict(
        division="1A", name="sample", sha256="a"*64, fps=30, pixelsPerMeter=100,
        cordLength=3, ball=[[100, 200, 1]]*2, grips=[[0, 0, 100, 100, 100]],
        steps=[dict(startFrame=0, title="sample", note="sample")],
        depth=[dict(frame=0, shoulderYawDeg=0, rightZ=0, leftZ=0, ballZ=[0])],
        axle=dict(axis=[0, 0, 1], evidence="front", turns=[]),
        routes=[dict(startFrame=0, nodes=route)],
        observations=[dict(frame=i, lines=lines, status=status) for i in range(2)],
        **kwargs))


def frame(*path):
    # Support chords run from (0,100) to (100,100) and then to (100,200).
    return dict(R=[[0, 0, 0]]*21, L=[[1, 0, 0]]*21,
                balls=[[1, -1, 0]], strings=[list(path)])


class StraightEvidence(unittest.TestCase):
    def test_review_checks_surface_and_order_even_for_equal_image_projections(self):
        target = dict(type="support",joint="L7",side="front",layer=0,along=.5,evidence="test")
        spec = plan([], status="not_visible",route=["R10","Y0",target,"Y0"])
        node = dict(joint="L7",side="front",layer=0,along=.5,point=[1.,0.,.0103])
        ok = frame("R10","Y0",[.9,0.,.01],node,"Y0")
        for bad in (frame("R10","Y0",dict(node,side="back"),"Y0"),
                    frame("R10","Y0",dict(node,layer=1),"Y0"),
                    frame("R10","Y0",dict(node,along=.4),"Y0"),
                    frame("R10",node,"Y0")):
            result = audit_supports([ok,bad],spec.ropes[0],0)
            self.assertEqual([r["frame"] for r in result],[1])
            self.assertEqual(result[0]["expected"][2]["side"],"front")

    def test_baked_wrap_is_not_mistaken_for_sag_on_a_taut_leg(self):
        spec = plan([[[10, 100], [90, 100]]])
        for layer in (0,1):
            r = support_radius(1,layer)
            support = dict(joint="L7",side="right",layer=layer,along=0.,point=[1+r,0.,0.])
            f = frame("R10", [.5,0.,r/2], [1.,0.,r], support, "Y0")
            row, = check_straight([f],spec)["review"]
            self.assertEqual((row["from"],row["to"],row["reason"]),("R10","L7","matched"))
            self.assertEqual((row["firstNode"],row["lastNode"]),(0,2))
            self.assertEqual((row["extraMm"],row["deviationPx"]),(0.,0.))

    def test_other_strand_can_hide_a_detour(self):
        spec = plan([[[10, 100], [90, 100]]])
        plain = frame("R10", "L7", "Y0")
        bent = frame("R10", [.5, -.4, .3], "L7", (0, 0, 0), "Y0")
        self.assertEqual(match_straight(plain, spec.ropes[0], 0), match_straight(bent, spec.ropes[0], 0))
        result = check_straight([bent], spec)
        json.dumps(result, allow_nan=False)
        row, = result["review"]
        self.assertEqual((row["span"], row["from"], row["to"]), (0, "R10", "L7"))
        self.assertEqual((row["coverage"], row["chordErrorPx"]), (.8, 0))
        self.assertEqual((row["pathErrorPx"], row["deviationPx"]), (0, 40))
        self.assertGreater(row["spanErrorPx"], 30)
        self.assertAlmostEqual(row["extraMm"], 414.214, places=3)

    def test_returning_strands_are_distinct_and_ambiguous(self):
        route = ["R10", "Y0", "L7", "Y0"]
        spec = plan([[[100, 110], [100, 190]]], route=route)
        f = frame(*route)
        self.assertEqual(match_straight(f, spec.ropes[0], 0), {})
        result = check_straight([f], spec)
        self.assertEqual([r["span"] for r in result["review"]], [1, 2])
        self.assertEqual(result["ambiguous"], 2)
        self.assertIsNone(result["maxDeviationPx"])

    def test_weak_strokes_fail_to_identify_a_span(self):
        f = frame("R10", "L7", "Y0")
        for line in ([[10, 100], [51, 100]], [[10, 106], [90, 106]],
                     [[10, 100], [50, 104], [90, 100]],
                     [[10, 100], [70, 100], [30, 100], [90, 100]]):
            self.assertFalse(match_straight(f, plan([line]).ropes[0], 0))
        lines = [[[10, 100], [70, 100]], [[95, 101], [5, 101]]]
        self.assertFalse(match_straight(f, plan(lines, status="uncertain").ropes[0], 0))
        self.assertEqual(match_straight(f, plan(lines).ropes[0], 0)[0]["line"], 1)
        self.assertEqual(check_straight([f], plan(lines))["matched"], 1)

    def test_deliberate_guide_bends_are_not_counted_as_false_sag(self):
        f = frame("R10", [.5, -.3, 0], "L7", "Y0")
        for curves, reason in (([], "guideBend"), (["tip"], "loop")):
            spec = plan([[[10, 100], [90, 100]]], route=["R10", "tip", "L7", "Y0"],
                        guides={"tip": [[0, 50, 130]]}, curves=curves)
            result = check_straight([f], spec)
            self.assertEqual(result["matched"], 0)
            self.assertEqual(result["review"][0]["reason"], reason)

    def test_named_span_without_visible_line_has_no_invented_error(self):
        spec = plan([], status="not_visible",
                    straightSpans=[dict(start=0, end=0, span=0, evidence="taut")])
        f = frame("R10", [.5, -.1, 0], "L7", "Y0")
        self.assertEqual(match_straight(f, spec.ropes[0], 0), {})
        row, = check_straight([f, f], spec)["review"]
        self.assertEqual((row["reason"], row["deviationPx"]), ("explicit", 10))
        self.assertIsNone(row["spanErrorPx"])
        self.assertIsNone(row["pathErrorPx"])
