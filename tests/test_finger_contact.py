import json
import unittest
from copy import deepcopy
from unittest.mock import patch

import numpy as np

from copycat.physics.fingers import (NAMES, articulate, audit, contact_timeline, finger_report,
                     pinned_poses, finger_directions, swept_distance)
from copycat.physics.surface import solve_surfaces
from copycat.checks.quality import rope_metrics
from copycat.checks.ballcheck import audit_ball
from copycat.checks.diagnostics import player_checks


def pose_free_digits(frames,annotations,guard):
    """Apply explicit direction keys to an already reconstructed track."""
    from copycat.motion import RIG
    changed = set()
    for i,k,directions in finger_directions([f["strings"] for f in frames],annotations):
        side,start = NAMES[k][0],1+4*(k%5)
        hand = frames[i][side]
        base = np.linalg.norm(np.asarray(hand[start])-hand[0])
        lengths = np.r_[base,RIG["fingers"][k%5]]
        points = hand[0]+np.cumsum(directions*lengths[:,None],axis=0)
        hand[start:start+4] = points.round(7).tolist()
        changed.add((i,k))
    for i,k in sorted(changed):
        side,start = NAMES[k][0],1+4*(k%5)
        pose = np.asarray(frames[i][side][start:start+4])
        if swept_distance(frames,i,side,start,pose[None])[0]<guard:
            raise ValueError(f"第 {i} 帧 {NAMES[k]} 指姿与球过近")


def frame(t, path):
    """Two isolated digits in the test plane, the others out of the way."""
    left = [[1.,1.,1.]]*21
    right = [[-1.,1.,1.]]*21
    left[5:9] = [[.2,y,0.] for y in (-.065,-.025,0.,.019)]
    right[9:13] = [[0.,y,0.] for y in (-.045,0.,.029,.05)]
    return dict(t=t, body=[[0.,1.,1.]]*17, L=left, R=right, balls=[[.3,0.,0.]],
                strings=[path])


def front(along=0.):
    return dict(joint="L7",along=along,side="front",layer=0,point=[.2,.019*along,.0103])


class FingerContact(unittest.TestCase):
    def test_zero_bend_and_fold_do_not_shorten_bones(self):
        for p in ([0.,.02,0.],[0.,.02,1e-15],[0.,-.04,0.]):
            hand = np.array([[0.,-.04,0.],[0.,0.,0.],p,[.01,.05,.012]])
            np.testing.assert_array_equal(pinned_poses(hand,1),hand[None])

    def test_swivel_preserves_base_pin_and_lengths(self):
        rest = np.array([[0.,-.04,0.],[.002,0.,0.],[0.,.022,.00543211],[0.,.037,.016]])
        poses = pinned_poses(rest,2)
        self.assertGreater(len(poses),1)
        self.assertTrue((poses[:,[0,2]]==rest[[0,2]]).all())
        lengths = np.linalg.norm(np.diff(poses,axis=1),axis=2)
        self.assertLess(abs(lengths-np.linalg.norm(np.diff(rest,axis=0),axis=1)).max(),2e-7)

    def test_articulation_avoids_a_returning_strand_without_moving_the_tie(self):
        path = ["R10",[.05,0.,0.],[.05,.02,.008],[-.05,.02,.008],[-.05,.20,.2],"Y0"]
        frames = [frame(t,path) for t in (0.,.033,.067)]
        for f in frames:
            f["R"][11:13] = [[0.,.024,.016],[0.,.041,.028]]
            f["balls"][0] = [.3,.2,.3]
        initial, = finger_report(frames[0])["otherStrandNear"]
        before = deepcopy(frames)
        articulate(frames, "1A")
        for a,b in zip(before,frames,strict=True):
            self.assertEqual(a["R"][:11],b["R"][:11])
            self.assertEqual(a["strings"],b["strings"])
            for hit in finger_report(b)["otherStrandNear"]:
                self.assertGreater(hit["clearanceMm"],initial["clearanceMm"])
        # The 12 mm limit on finger motion is binding. The final string
        # projection takes up any penetration left by the pose fit.
        solve_surfaces(frames,0)
        for a,b in zip(before,frames,strict=True):
            self.assertEqual(a["R"][:11],b["R"][:11])
            self.assertFalse(finger_report(b)["penetrations"])
        self.assertFalse(audit(frames,"1A")["otherStrandReview"])

    def test_free_digit_keyframes_keep_the_wrist_and_rigid_links(self):
        frames = [frame(i*.1,["R10","Y0"]) for i in range(3)]
        for f in frames:
            f["L"][0] = [f["t"],.25,0.]
            f["L"][1] = [f["t"],.25,.043]
        row = dict(digit="LThumb",evidence="test",keys=[
            [0,[43,0,0],[82,0,0],[113,0,0],[139,0,0]],
            [2,[0,43,0],[0,82,0],[0,113,0],[0,139,0]]])
        pose_free_digits(frames,[row],.053)
        for f in frames:
            self.assertEqual(f["L"][0],[f["t"],.25,0.])
            lengths = np.linalg.norm(np.diff(f["L"][:5],axis=0),axis=1)
            np.testing.assert_allclose(lengths,[.043,.039,.031,.026],atol=2e-7)
        tip = np.array(frames[1]["L"][4])-frames[1]["L"][0]
        np.testing.assert_allclose(tip,.139*np.array([1,1,0])/np.sqrt(2),atol=1e-7)
        with self.assertRaisesRegex(ValueError,"挂绳"):
            pose_free_digits(frames,[dict(row,digit="RMiddle")],.053)
        with self.assertRaisesRegex(ValueError,"重合"):
            pose_free_digits(frames,[dict(row,keys=[[0,[0,0,0]]+row["keys"][0][2:]])],.053)
        with self.assertRaisesRegex(ValueError,"球过近"):
            frames[1]["balls"][0] = frames[1]["L"][4]
            pose_free_digits(frames,[row],.053)

    def test_five_digits_per_hand_do_not_include_wrists(self):
        path = ["CW","L0","L1","L8","L11","L14","L19",
                "R0","R4","R5","R9","R13","R20","Y0"]
        report = finger_report(dict(frame(0,path),weight=[0.,0.,.3]))
        self.assertEqual(report["attached"],NAMES)
        self.assertEqual([v["digit"] for v in report["contacts"]],NAMES)
        self.assertTrue(all(v["role"]=="support" for v in report["contacts"]))

    def test_order_multiplicity_and_event_boundaries(self):
        frames = [frame(0,["R10",front(),"Y0"]),
                  frame(.1,["R10",[.05,0.,0.],front(),"Y0"]),
                  frame(.2,["R10",front(),[.2,0.,.1],front(),"Y0"]),
                  frame(.3,["R10",front(),"Y0"])]
        r = finger_report(frames[2])
        self.assertEqual([v["joint"] for v in r["contacts"]],["R10","L7","L7"])
        first = np.hypot(200,10.3)
        self.assertEqual([v["arcMm"] for v in r["contacts"]],[0.,round(first,3),round(first+179.4,3)])
        self.assertEqual(r["contacts"][0]["role"],"tie")
        self.assertFalse(r["otherStrandNear"])
        timeline = contact_timeline(frames)
        self.assertEqual(list(timeline["digits"]),NAMES)
        self.assertEqual(timeline["digits"]["RThumb"],
                         [dict(startFrame=0,endFrame=3,contacts=[])])
        index = timeline["digits"]["LIndex"]
        self.assertEqual([(p["startFrame"],p["endFrame"],len(p["contacts"])) for p in index],
                         [(0,1,1),(2,2,2),(3,3,1)])
        self.assertEqual([(e["frame"],e["action"],e["count"]) for e in timeline["events"]],
                         [(2,"pickup",1),(3,"release",1)])
        json.dumps(timeline,allow_nan=False)

    def test_sliding_across_a_joint_keeps_the_material_visit(self):
        frames = [frame(0,["R10",front(),"Y0"]),frame(.1,["R10",front(.5),"Y0"]),
                  frame(.2,["R10",dict(front(1.),joint="L8",along=0.),"Y0"])]
        timeline = contact_timeline(frames)
        self.assertEqual([e["action"] for e in timeline["events"]],["slide","slide"])
        self.assertEqual(timeline["events"][-1]["fromJoint"],"L7")
        self.assertEqual(timeline["events"][-1]["joint"],"L8")
        self.assertEqual(rope_metrics(frames)["stableTriplets"],1)
        c = finger_report(frames[1])["contacts"][1]
        self.assertEqual((c["side"],c["along"],c["offsetMm"]),("front",.5,[0.,0.,10.3]))

    def test_surface_points_do_not_exempt_the_chord_between_them(self):
        # Both ends of the edge are outside, but it cuts through the digit.
        f = frame(0,["R10",front(),[.2,0.,-.0103],"Y0"])
        hit, = finger_report(f)["penetrations"]
        self.assertEqual((hit["digit"],hit["segment"],hit["clearanceMm"]),("LIndex",1,-10.05))
        # Check the whole display envelope, even between the old guard
        # and the full finger radius. Exact tangency is allowed.
        for z,expected in ((.009,-1.05),(.01005,0.)):
            f = frame(0,["R10",[.1,0.,z],[.25,0.,z],"Y0"])
            hits = finger_report(f)["penetrations"]
            self.assertEqual([h["clearanceMm"] for h in hits],[expected] if expected else [])

    def test_tied_digit_still_checks_segment_interiors(self):
        f = frame(0,["R10",[.001,0.,0.],[.04,0.,0.],[.04,.02,0.],[-.04,.02,0.],
                     [-.1,0.,.1],"Y0"])
        hit, = finger_report(f)["otherStrandNear"]
        self.assertEqual((hit["digit"],hit["bone"],hit["segment"],hit["distanceMm"]),
                         ("RMiddle",["R10","R11"],3,0.))

    def test_second_cord_crossing_and_unbound_near_pass(self):
        f = frame(0,["R10","Y0"])
        self.assertEqual(finger_report(f)["nearMm"],{"LIndex":0.})
        f["L"][9:13] = [[.15,y,0.] for y in (-.03,.02,.05,.07)]
        f["balls"].append([-.1,.02,0.])
        f["strings"].append(["L10","Y1"])
        r = finger_report(f)
        hit, = [item for item in r["otherStrandNear"] if item["digit"]=="RMiddle"]
        self.assertEqual((hit["cord"],hit["segment"],hit["distanceMm"]),(1,0,0.))
        self.assertEqual(r["attached"],["LMiddle","RMiddle"])
        f["axes"] = [[0,0,1],[0,0,1]]
        frames = [f,dict(f,t=.1)]
        # Force the raw crossing on each strand to check which tie is exempt
        # independently of the player's successful avoidance corrections.
        def crossing(frames,division,steps,*,cord):
            side = ("R","L")[cord]
            yield 0,[np.array([f[side][10],f["balls"][cord]])]
        with patch("copycat.physics.fingers.intervals",crossing):
            between = audit(frames,"3A",steps=2)
        self.assertEqual([(h["cord"],h["digit"]) for h in between["otherStrandReview"]],
                         [(0,"LMiddle"),(1,"RMiddle")])
        rows = player_checks(frames,[.1],division="3A")
        self.assertEqual([h["digit"] for h in rows[1]["penetrations"]],["RMiddle"])
        self.assertEqual(rows[1]["penetrations"][0]["cord"],1)
        drawn = audit_ball(frames,"3A",2)
        self.assertEqual({h["cord"] for h in drawn["penetrations"]},{0,1})
        self.assertFalse(any(h["digit"]=="LMiddle" and h["cord"]==1 for h in drawn["penetrations"]))

    def test_rendered_paths_check_the_final_exposure_even_when_the_shell_clears(self):
        frames = [dict(frame(t,["R10","Y0"]),axes=[[0,0,1]]) for t in (0.,.1)]
        result = audit_ball(frames,"1A",2)
        self.assertFalse(result["failedSeconds"])
        last = result["penetrations"][-1]
        self.assertEqual((last["between"],last["digit"]),([1,1],"LIndex"))
        row, = player_checks(frames,[.1],division="1A")
        hit, = row["penetrations"]
        self.assertEqual(hit["clearanceMm"],-10.05)
        self.assertEqual(hit["clearanceMm"],last["clearanceMm"])

    def test_hidden_catch_is_reported_as_unmeasurable(self):
        frames = [dict(frame(t,["R10","Y0"]),axes=[[0,0,1]],balls=[[.003,0.,0.]]) for t in (0.,.1)]
        result = audit_ball(frames,"1A",2)
        self.assertEqual(result["missingSurfaceSeconds"],[0.,.05,.1])
        self.assertIsNone(result["minShellClearanceMm"])
        row, = player_checks(frames,[.05],division="1A")
        self.assertIsNone(row["bearingClearanceMm"])
        self.assertIsNone(row["surfaceHeadClearanceMm"])
        json.dumps(result,allow_nan=False)

    def test_player_remeshing_and_unnamed_return_to_pin(self):
        a = frame(0,["R10",[.12,0.,0.],front(),"Y0"])
        b = frame(.1,["R10",[.04,0.,0.],[.14,0.,0.],front(),"Y0"])
        result = audit([a,b],"1A")
        self.assertFalse(result["otherStrandReview"])
        self.assertFalse(result["transitionReview"])
        path = ["R10",front(),[.2,0.,.1],[.2,0.,0.],"Y0"]
        hit, = finger_report(frame(0,path))["otherStrandNear"]
        self.assertEqual((hit["digit"],hit["segment"],hit["distanceMm"]),("LIndex",2,0.))
        self.assertFalse(result["transitionReview"])
        json.dumps(result,allow_nan=False)

    def test_release_proximity_is_only_a_transition(self):
        a = frame(0,["R10",front(),"Y0"])
        b = frame(.1,["R10",[.2,0.,-.03],"Y0"])
        # Simulate a faulty interpolator. Its intermediate edge crosses
        # the digit even though both source frames are clear.
        xyz = np.array([[0.,0.,0.],[.2,0.,0.],[.3,0.,0.]])
        with patch("copycat.physics.fingers.intervals",return_value=[(0,[xyz])]):
            result = audit([a,b],"1A",steps=2)
            retained = audit([a,frame(.1,["R10",front(),"Y0"])],"1A",steps=2)
        self.assertEqual(retained["otherStrandReview"],retained["penetrations"])
        self.assertFalse(retained["transitionReview"])
        self.assertFalse(result["otherStrandReview"])
        hit, = result["transitionReview"]
        self.assertEqual((hit["digit"],hit["between"]),("LIndex",[0,1]))
        self.assertEqual(result["penetrations"],[hit])
        self.assertEqual(contact_timeline([a,b])["digits"]["LIndex"][-1]["contacts"],[])
