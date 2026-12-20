import json
import unittest
from copy import deepcopy

import numpy as np

from copycat.physics.fingers import (NAMES, articulate, audit, contact_timeline, finger_report,
                     pinned_poses, finger_directions, swept_distance)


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
        self.assertTrue(finger_report(frames[0])["otherStrandNear"])
        before = deepcopy(frames)
        articulate(frames)
        for a,b in zip(before,frames,strict=True):
            self.assertEqual(a["R"][:11],b["R"][:11])
            self.assertEqual(a["strings"],b["strings"])
            self.assertFalse(finger_report(b)["otherStrandNear"])
        self.assertFalse(audit(frames)["otherStrandReview"])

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
        frames = [frame(0,["R10","L7","Y0"]),
                  frame(.1,["R10",[.05,0.,0.],"L7","Y0"]),
                  frame(.2,["R10","L7",[.2,0.,.1],"L7","Y0"]),
                  frame(.3,["R10","L7","Y0"])]
        r = finger_report(frames[2])
        self.assertEqual([v["joint"] for v in r["contacts"]],["R10","L7","L7"])
        self.assertEqual([v["arcMm"] for v in r["contacts"]],[0.,200.,400.])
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

    def test_player_remeshing_and_unnamed_return_to_pin(self):
        a = frame(0,["R10",[.12,0.,0.],"L7","Y0"])
        b = frame(.1,["R10",[.04,0.,0.],[.14,0.,0.],"L7","Y0"])
        result = audit([a,b])
        self.assertFalse(result["otherStrandReview"])
        self.assertFalse(result["transitionReview"])
        path = ["R10","L7",[.2,0.,.1],[.2,0.,0.],"Y0"]
        result = audit([frame(0,path),frame(.1,path)])
        hit, = result["otherStrandReview"]
        self.assertEqual((hit["digit"],hit["segment"],hit["distanceMm"]),("LIndex",2,0.))
        self.assertFalse(result["transitionReview"])
        json.dumps(result,allow_nan=False)

    def test_release_proximity_is_only_a_transition(self):
        a = frame(0,["R10","L7","Y0"])
        b = frame(.1,["R10",[.2,0.,.005],"Y0"])
        result = audit([a,b])
        self.assertFalse(result["otherStrandReview"])
        hit, = result["transitionReview"]
        self.assertEqual((hit["digit"],hit["between"]),("LIndex",[0,1]))
        self.assertEqual(contact_timeline([a,b])["digits"]["LIndex"][-1]["contacts"],[])
