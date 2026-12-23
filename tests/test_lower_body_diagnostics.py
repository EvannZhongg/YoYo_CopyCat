"""Lower body proximity is independent of chest and ball-shell clearances."""
import json
import unittest

import numpy as np

from copycat.checks.diagnostics import diagnose
from copycat.demo import hand
from copycat.editing import summary
from copycat.motion import DIVISIONS, Motion


def knee_crossing(depths, *, division="4A"):
    # Horizontal strands at knee height allow an isolated leg crossing.
    dual = DIVISIONS[division]["count"] == 2
    frames = []
    for i,z in enumerate(depths):
        body = np.zeros((17,3))
        body[:5] = [0,.12,.08]
        body[5:9] = [[.2,0,0],[-.2,0,0],[.35,-.2,.14],[-.35,-.2,.14]]
        body[11:] = [[.1,-.49,0],[-.1,-.49,0],[.14,-.92,z],[-.14,-.92,z],
                     [.16,-1.35,z],[-.16,-1.35,z]]
        left = hand(np.zeros(3),-1,.4)
        left += [.4,-.92,.03]-left[10]
        right = hand(np.zeros(3),1,.4)
        right += [-.4,-.92,0]-right[10]
        body[9:11] = left[0],right[0]
        end = [.4,-.92,0]
        balls = [end,[-.4,-.92,.03]] if dual else [[.2,0,.5]]
        strings = [["R10","Y0"],["L10","Y1"]] if dual else [["R10",end]]
        frames.append(dict(t=i*.04,body=body.tolist(),L=left.tolist(),R=right.tolist(),
                           axes=[[0,0,1]]*len(balls),balls=balls,strings=strings))
    return Motion(version="yoyo/4",name="过膝",source="agent",division=division,
                  duration=.08,fps=25,frames=frames,steps=[dict(t=0,title="过膝",note="沿膝高横向穿绳")])


class LowerBodyDiagnostics(unittest.TestCase):
    def test_drawn_sweep_flags_a_side_change_between_clear_samples(self):
        clip = knee_crossing([-.2,.2])
        # At thirds the two knee positions straddle the line. Move them
        # farther apart so even those samples are outside the shin shells.
        for frame,z in zip(clip.frames,(-.4,.4),strict=True):
            for j in range(13,17):
                frame.body[j] = (*frame.body[j][:2],z)
        drawn = diagnose(clip,substeps=3)["ballSurface"]
        self.assertEqual(drawn["lowerBodyFailedSeconds"],[])
        hits = drawn["lowerBodySweepReview"]
        self.assertTrue({"LThigh","RThigh"} <= {h["part"] for h in hits})
        for hit in hits:
            self.assertEqual(hit["between"],[0,1])
            self.assertEqual(hit["seconds"],[.013333,.026667])
            self.assertLess(hit["clearanceMm"],0)

    def test_hands_overlap_only_between_frames(self):
        clip = knee_crossing([.2,.2])
        for frame,x in zip(clip.frames,(-.3,.3),strict=True):
            wrist = np.array(frame.R[0])+[x,0.,0.]
            frame.body[9] = tuple(wrist)
            frame.L = list(map(tuple,hand(wrist,-1,.4)))
        report = diagnose(clip,substeps=2,at=[0.,.02])
        self.assertEqual(report["handPairReview"],[])
        first,mid = report["player"]
        self.assertGreater(first["handPairClearanceMm"],0)
        self.assertLess(mid["handPairClearanceMm"],0)
        self.assertEqual(report["subframes"]["handPairReviewSeconds"],[.02])
        self.assertEqual(report["subframes"]["minHandPairClearanceMm"],mid["handPairClearanceMm"])

    def test_arm_crosses_chest_only_between_frames(self):
        clip = knee_crossing([0,0])
        for frame,z in zip(clip.frames,(-.26,.26)):
            frame.body[7] = (.14,-.15,z)
            frame.body[9] = (.11,-.34,z)
            frame.L = list(map(tuple,hand(np.array(frame.body[9]),-1,.4)))
        report = diagnose(clip,substeps=2,at=[0.,.02])
        self.assertEqual(report["armTorsoReview"],[])
        first,mid = report["player"]
        self.assertEqual(first["armTorsoClearanceMm"],report["sourceFrames"][0]["armTorsoClearanceMm"])
        self.assertLess(mid["armTorsoClearanceMm"]["L"],0)
        self.assertEqual(report["subframes"]["armTorsoReviewSeconds"],[.02])
        self.assertEqual(report["subframes"]["minArmTorsoClearanceMm"],mid["armTorsoClearanceMm"])

    def test_frame_and_summary_include_lower_body_for_both_playback_modes(self):
        for division in ("2A","4A"):
            with self.subTest(division=division):
                clip = knee_crossing([0,.2],division=division)
                report = diagnose(clip)
                self.assertEqual(report["lowerBodyReview"],[0])
                self.assertLess(report["minCordLowerBodyClearanceMm"],0)
                self.assertGreater(report["minCordTorsoClearanceMm"],0)
                self.assertGreater(report["sourceFrames"][1]["cordLowerBodyClearanceMm"],0)
                self.assertEqual(summary(clip,geometry=True)["issues"]["lowerBodyCollisions"],[0])

    def test_dual_cords_share_failure_times_but_keep_per_cord_clearances(self):
        report = diagnose(knee_crossing([-.2,.2],division="3A"),substeps=2,at=[.02])
        self.assertEqual(report["subframes"]["lowerBodyFailedSeconds"],[.02])
        self.assertEqual(report["ballSurface"]["lowerBodyFailedSeconds"],[.02])
        self.assertEqual([row["cord"] for row in report["player"]],[0,1])
        for row in report["player"]:
            self.assertLess(row["cordLowerBodyClearanceMm"],0)
            self.assertLess(row["surfaceLowerBodyClearanceMm"],0)
        for field in ("handLowerBodyClearanceMm","forearmLowerBodyClearanceMm"):
            self.assertEqual(report["player"][0][field],report["player"][1][field])

    def test_hand_and_forearm_proximity_use_interpolated_pose_without_failing_cord(self):
        clip = knee_crossing([.2,.2])
        for frame,z in zip(clip.frames,(-.2,.6),strict=True):
            frame.body[7] = (.14,-.92,z+.26)
            frame.body[9] = (.14,-.92,z)
            frame.L = list(map(tuple,hand(np.array(frame.body[9]),-1,.4)))
        report = diagnose(clip,substeps=2,at=[0.,.02,.04])
        first,mid,last = report["player"]
        for field in ("handLowerBodyClearanceMm","forearmLowerBodyClearanceMm"):
            self.assertEqual(first[field],report["sourceFrames"][0][field])
            self.assertEqual(last[field],report["sourceFrames"][1][field])
            self.assertGreater(first[field]["L"],0.)
            self.assertGreater(last[field]["L"],0.)
            self.assertLess(mid[field]["L"],0.)
            self.assertGreater(mid[field]["R"],0.)
        self.assertGreater(mid["cordLowerBodyClearanceMm"],0.)
        self.assertEqual(report["lowerBodyReview"],[])
        swept = report["subframes"]
        self.assertEqual(swept["handLowerBodyReviewSeconds"],[.02])
        self.assertEqual(swept["minHandLowerBodyClearanceMm"],mid["handLowerBodyClearanceMm"])
        self.assertEqual(swept["minForearmLowerBodyClearanceMm"],mid["forearmLowerBodyClearanceMm"])
        self.assertEqual(swept["lowerBodyFailedSeconds"],[])

    def test_missing_lower_body_is_unknown_and_json_safe(self):
        clip = knee_crossing([0,0])
        for f in clip.frames:
            f.body[11:] = [(0.,0.,0.)]*6
        report = diagnose(clip,substeps=2,at=[.02])
        self.assertIsNone(report["sourceFrames"][0]["cordLowerBodyClearanceMm"])
        self.assertIsNone(report["minCordLowerBodyClearanceMm"])
        self.assertIsNone(report["subframes"]["minCordLowerBodyClearanceMm"])
        self.assertIsNone(report["ballSurface"]["minSurfaceLowerBodyClearanceMm"])
        self.assertIsNone(report["player"][0]["cordLowerBodyClearanceMm"])
        self.assertIsNone(report["player"][0]["surfaceLowerBodyClearanceMm"])
        self.assertEqual(report["player"][0]["armTorsoClearanceMm"],{"L":None,"R":None})
        for field in ("handLowerBodyClearanceMm","forearmLowerBodyClearanceMm"):
            self.assertEqual(report["sourceFrames"][0][field],{"L":None,"R":None})
            self.assertEqual(report["player"][0][field],{"L":None,"R":None})
        self.assertEqual(report["lowerBodyReview"],[])
        self.assertEqual(report["subframes"]["lowerBodyFailedSeconds"],[])
        self.assertEqual(report["ballSurface"]["lowerBodyFailedSeconds"],[])
        self.assertEqual(report["ballSurface"]["lowerBodySweepReview"],[])
        json.dumps(report,allow_nan=False)

    def test_midpoint_intersection_is_distinct_from_ball_or_chest_contact(self):
        report = diagnose(knee_crossing([-.2,.2]),substeps=2,at=[.02])
        self.assertEqual(report["lowerBodyReview"],[])
        self.assertGreater(report["minCordLowerBodyClearanceMm"],0)
        sub = report["subframes"]
        surface = report["ballSurface"]
        row, = report["player"]
        self.assertEqual(sub["lowerBodyFailedSeconds"],[.02])
        self.assertEqual(surface["lowerBodyFailedSeconds"],[.02])
        self.assertEqual(surface["failedSeconds"],[])
        self.assertEqual(surface["torsoFailedSeconds"],[])
        self.assertLess(row["cordLowerBodyClearanceMm"],0)
        self.assertLess(row["surfaceLowerBodyClearanceMm"],0)
        self.assertEqual(row["cordLowerBodyClearanceMm"],sub["minCordLowerBodyClearanceMm"])
        self.assertEqual(row["surfaceLowerBodyClearanceMm"],surface["minSurfaceLowerBodyClearanceMm"])
