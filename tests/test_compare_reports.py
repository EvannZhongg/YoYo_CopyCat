import json
import unittest

from copycat.checks.review import compare_reports, observation_digest


def report(error):
    return dict(
        videoSha256="1"*64, motionSha256="2"*64, calibrationSha256="3"*64,
        observationsSha256="4"*64, projectionSha256="5"*64, hypothesis="base", division="1A", fps=30., frames=2, substeps=4,
        sourceFrames=[dict(frame=0,t=0.),dict(frame=1,t=.033333)],
        coverage=dict(fullyChecked=1), failed=[],supportAudit=dict(mismatchedFrames=[]),
        ropes=[dict(lengthMode="adaptive",unresolvedMm=dict(median=1,max=2,worstFrame=0))],
        penetrationReview=[],minArmClearanceMm=3,minCordHeadClearanceMm=2,minCordTorsoClearanceMm=3,minCordNeckClearanceMm=3,minBallHeadClearanceMm=3,
        minCordLowerBodyClearanceMm=4,
        subframes=dict(penetrations=[],minArmClearanceMm=2,minCordLowerBodyClearanceMm=3,minCordHeadClearanceMm=3,minCordTorsoClearanceMm=3,minCordNeckClearanceMm=2),
        ballSurface=dict(penetrations=[],failedSeconds=[],maxAbsDrawnLengthDeltaMm=2,
                         minSurfaceLowerBodyClearanceMm=3,lowerBodyFailedSeconds=[]),
        straight=dict(review=[{"frame":0,"line":1,"span":0,"from":"R10","to":"L7",
                               "reason":"matched","spanErrorPx":error}]))


class CompareReports(unittest.TestCase):
    def test_window_includes_unmatched_strokes_despite_stable_straight_scores(self):
        a,b = report(1),report(1)
        for r,value in ((a,4),(b,15)):
            r["sourceFrames"][0].update(edges=[1,1])
            r["sourceFrames"][1].update(edges=[2,3,value])
        result = compare_reports(a,b,"1:1")
        self.assertEqual(result["lines"]["matched"],0)
        window = result["edgeWindow"]
        self.assertEqual(window["meanWorstEdgePx"],dict(before=4,after=15,delta=11))
        self.assertEqual(window["largestIncreases"][0]["line"],2)
        with self.assertRaises(ValueError):
            compare_reports(a,b,"1:2")

    def test_reference_digest_excludes_fitting_choices_but_binds_projection_and_spans(self):
        class Spec(dict):
            routes = [["R10","L7","Y0"]]
        row = dict(frame=0,status="visible",lines=[[[10,20],[30,40]]],masks=[],limit=3)
        spec = Spec(pixelsPerMeter=300,ball=[[20,30,.6]],observations=[row])
        spec.ropes = [spec]
        baseline = observation_digest(spec)
        row["lineHints"] = [dict(cord=0,weight=.5)]
        self.assertEqual(baseline,observation_digest(spec))
        row["lineHints"] = [dict(cord=0,span=0,use="fit",evidence="seen")]
        targeted = observation_digest(spec)
        self.assertNotEqual(baseline,targeted)
        row["lineHints"] = [dict(cord=0,span=0,use="review",evidence="held out")]
        self.assertEqual(targeted,observation_digest(spec))
        for change in (dict(lineHints=[dict(cord=0,span=1)]),dict(limit=4),dict(masks=[[3,4,1]]),
                       dict(lines=[[[11,20],[30,40]]])):
            spec["observations"] = [row | change]
            self.assertNotEqual(targeted,observation_digest(spec))
        spec["observations"] = [row]
        spec["ball"][0][0] += 1
        self.assertNotEqual(targeted,observation_digest(spec))

    def test_same_video_division_and_timeline_required(self):
        for changes in (dict(videoSha256="a"*64),dict(fps=29),dict(division="5A"),
                        dict(frames=4),dict(sourceFrames=[dict(frame=0,t=0),dict(frame=1,t=.04)]),
                        dict(observationsSha256=None)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                compare_reports(report(1),report(3)|changes)
        with self.assertRaises(ValueError):
            compare_reports({},report(1))

    def test_different_references_report_geometry_without_comparing_errors(self):
        after = report(4)
        after.update(observationsSha256="a"*64,projectionSha256="b"*64,substeps=8,failed=[1])
        after["supportAudit"]["mismatchedFrames"] = [1]
        after["subframes"]["minArmClearanceMm"] = -2
        after["subframes"]["minCordLowerBodyClearanceMm"] = -3
        after["ballSurface"].update(minSurfaceLowerBodyClearanceMm=-4,lowerBodyFailedSeconds=[.015])
        result = compare_reports(report(1),after)
        self.assertEqual(result["lines"]["status"],"observationsDiffer")
        self.assertNotIn("medianPx",result["lines"])
        self.assertFalse(result["sameSubsteps"])
        self.assertEqual(result["after"]["supportMismatchCount"],1)
        self.assertEqual(result["after"]["failedFrames"],[1])
        self.assertEqual(result["after"]["geometry"]["minArmClearanceMm"],-2)
        self.assertEqual(result["before"]["geometry"]["minCordLowerBodyClearanceMm"],3)
        self.assertEqual(result["after"]["geometry"]["minCordLowerBodyClearanceMm"],-3)
        self.assertEqual(result["after"]["geometry"]["minSurfaceLowerBodyClearanceMm"],-4)
        self.assertEqual(result["after"]["geometry"]["lowerBodyFailures"],1)

    def test_lower_body_minimum_ignores_missing_samples(self):
        a,b = report(1),report(2)
        a["minCordLowerBodyClearanceMm"] = b["minCordLowerBodyClearanceMm"] = None
        a["subframes"]["minCordLowerBodyClearanceMm"] = None
        result = compare_reports(a,b)
        self.assertIsNone(result["before"]["geometry"]["minCordLowerBodyClearanceMm"])
        self.assertEqual(result["after"]["geometry"]["minCordLowerBodyClearanceMm"],3)

    def test_alternative_pickup_compares_whole_paths_without_reusing_span_errors(self):
        a,b = report(1),report(7)
        b.update(hypothesis="pickup", observationsSha256="a"*64)
        a["sourceFrames"][0].update(edges=[6])
        b["sourceFrames"][0].update(edges=[30],lineEvidence=[dict(line=0,pathErrorPx=4)])
        result = compare_reports(a,b)
        self.assertEqual(result["lines"]["status"],"assignmentsDiffer")
        self.assertEqual(result["edgeWindow"]["target"],"wholePath")
        self.assertEqual(result["edgeWindow"]["meanWorstEdgePx"]["delta"],-2)

    def test_matching_requires_the_same_frame_line_and_material_span(self):
        for change in (dict(frame=1),dict(line=0),dict(cord=0,span=1),dict(to="L8"),dict(reason="ambiguous")):
            after = report(4)
            after["straight"]["review"][0].update(change)
            self.assertEqual(compare_reports(report(2),after)["lines"]["status"],"noCommonSpans")
        result = compare_reports(report(2),report(4))
        self.assertEqual(result["lines"]["matched"],1)
        self.assertEqual(result["lines"]["worse"][0]["deltaPx"],2)
        self.assertEqual(result["lines"]["p95Px"]["delta"],2)
        json.dumps(result,allow_nan=False)

    def test_explicit_assignments_override_auto_matches_and_include_short_curves(self):
        a,b = report(2),report(9)
        for r,x in ((a,8),(b,3)):
            r["sourceFrames"][0]["lineEvidence"] = [dict(line=1,span=0,spanErrorPx=x),
                                                   dict(line=2,span=1,spanErrorPx=x)]
        result = compare_reports(a,b)["lines"]
        self.assertEqual(result["matched"],2)
        self.assertEqual(result["medianPx"]["delta"],-5)
        self.assertEqual(result["worse"],[])
