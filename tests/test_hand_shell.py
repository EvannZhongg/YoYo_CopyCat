"""Whole-strand contact with the wrist, thumb saddle and flattened palm."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from copycat.checks.ballcheck import audit_ball, sweep_review
from copycat.checks.diagnostics import diagnose
from copycat.editing import summary
from copycat.motion import CORD_RADIUS, RIG, Motion
from copycat.playback import sample
from copycat.physics.armcord import hand_shell_gaps
from copycat.physics.fingers import hand_shell_penetrations
from copycat.physics.surface import register


def open_hand():
    hand = np.zeros((21,3))
    hand[5:,1] = RIG["palm"]
    hand[5,0] = RIG["handShell"]["palmSpread"]/2
    hand[17,0] = -hand[5,0]
    hand[10,1] += RIG["fingers"][2][0]
    return hand


class HandShell(unittest.TestCase):
    def test_sweep_detects_side_switch_between_two_clear_drawn_paths(self):
        hands = dict(body=np.zeros((17,3)),L=open_hand()+1,R=open_hand())
        first = np.array([[-.15,.05,.04],[.15,.05,.04]])
        last = np.array([[-.15,.05,-.04],[-.12,.05,-.04],[.15,.05,-.04]])
        path = ["L10","Y0"]
        for points in (first,last):
            self.assertFalse(hand_shell_penetrations(hands,points,path,1))
        hit, = sweep_review((hands,first),(hands,last),path,1)
        self.assertEqual((hit["side"],hit["cord"]),("R",1))
        self.assertLess(hit["clearanceMm"],-2*CORD_RADIUS*1000)
        moved = {s:h-[0,0,.08] for s,h in hands.items()}
        self.assertFalse(sweep_review((hands,first),(moved,last),path,1))

    def test_sweep_catches_the_departing_leg_when_index_support_is_stationary(self):
        hand = open_hand()
        hand[5:9] = [[.05,.09,0],[.05,.12,0],[.05,.15,0],[.05,.17,0]]
        hands = dict(body=np.zeros((17,3)),L=open_hand()+1,R=hand)
        support = [.038,.15,0]
        path = ["L10",dict(joint="R7",point=support,along=0,side="left",layer=0),"Y1"]
        def route(z):
            return np.array([[0,.15,0],support,[.038,.15,z],[.08,.15,z]])
        first,last = route(.012),route(-.012)
        for points in (first,last):
            self.assertFalse(sweep_review((hands,points),(hands,points),path,1))
        hit, = sweep_review((hands,first),(hands,last),path,1)
        self.assertEqual((hit["digit"],hit["cord"]),("RIndex",1))
        self.assertLess(hit["clearanceMm"],-9)

    def test_free_adaptive_span_clears_moving_palm_without_wrist_wrap(self):
        frames = []
        for i,z in enumerate((-.06,.06)):
            left = open_hand()+[0.,0.,z]
            right = open_hand()
            right += [-.2,.06,.006]-right[10]
            body = np.full((17,3),1.)
            body[9:11] = left[0],right[0]
            body[7:9] = body[9:11]-[0.,RIG["forearm"],0.]
            body[5:7] = body[7:9]-[0.,0.,RIG["upperArm"]]
            frames.append(dict(t=i*.04,body=body.tolist(),L=left.tolist(),R=right.tolist(),
                               balls=[[.2,.06,.006]],axes=[[0,0,1]],strings=[["R10","Y0"]],
                               unresolved=[.08]))
        row, = sample(frames,[(0,1,.02)],division="1A",surface=True)
        self.assertLessEqual(row["length"],.48)
        for key in ("path","surface"):
            hits = hand_shell_penetrations(dict(L=open_hand(),R=right),row[key],frames[0]["strings"][0])
            self.assertFalse(hits,key)
        # Both the bowed midpoint and the next exposure are individually
        # clear, yet the hand would have to pass through the span.
        report = audit_ball(frames,"1A",steps=4)
        self.assertFalse(report["handShellPenetrations"])
        hit, = report["handSweepReview"]
        self.assertEqual((hit["side"],hit["between"]),("L",[0,1]))
        self.assertEqual(hit["seconds"],[.02,.03])

    def test_registration_prefers_clear_palm_with_identical_projection(self):
        class Plan(dict):
            fit_observations = [{}]
            rope = SimpleNamespace(traced={})

        right = open_hand()
        right += [-.2,.06,.003]-right[10]
        frame = dict(L=open_hand().tolist(), R=right.tolist(), body=[[1.,1.,1.]]*17,
                     balls=[[.2,.06,.003]], strings=[["R10","Y0"]])
        clear = dict(frame, L=(open_hand()+[0.,0.,.04]).tolist())
        with patch("copycat.physics.surface.registration_candidates",return_value=[frame.copy(),clear]), \
             patch("copycat.physics.surface.project",return_value=(["R10","Y0"],{})), \
             patch("copycat.physics.armcord.body_gaps",return_value=(np.ones(1),)):
            register(frame,0,[],{},None,True,Plan(division="1A"),0)
        self.assertEqual(frame["L"],clear["L"])

    def test_full_segment_and_rotation_match_flattened_palm(self):
        hand = open_hand()
        path = np.array([[-.09,.06,.01],[.09,.06,.01]])
        gap,u,normal = hand_shell_gaps("L",hand,path)
        self.assertLess(gap[0],-.009)
        self.assertGreater(gap[0],-.012)
        self.assertAlmostEqual(u[0],.5,places=6)
        self.assertGreater(normal[0,2],.99)
        self.assertAlmostEqual(np.linalg.norm(normal[0]),1.)
        for end in path:
            self.assertGreater(hand_shell_gaps("L",hand,[end,end])[0][0],0.)
        # A spherical envelope with the palm's full width would reject this.
        path[:,2] = .028
        self.assertGreater(hand_shell_gaps("R",hand,path)[0][0],.006)
        hand[:,[0,2]] = hand[:,[2,0]]
        self.assertLess(hand_shell_gaps("R",hand,path)[0][0],-.01)

    def test_wrist_and_thumb_saddle_use_their_own_dimensions(self):
        hand = open_hand()
        shell = RIG["handShell"]
        end = np.array([0.,-shell["wristRadii"][1],0.])
        gap,_,normal = hand_shell_gaps("R",hand,[end,end])
        self.assertAlmostEqual(gap[0],-CORD_RADIUS)
        np.testing.assert_allclose(normal[0],[0.,-1.,0.])
        path = np.array([[.071,0.,-.05],[.071,0.,.05]])
        self.assertGreater(hand_shell_gaps("R",hand,path)[0][0],0.)
        hand[1:3] = [.095,0.,0.]
        self.assertLess(hand_shell_gaps("R",hand,path)[0][0],0.)

    def test_tie_exemption_stops_before_long_edge_or_return(self):
        hand = open_hand()
        hand[10] = [0.,.083,0.]
        frame = dict(L=hand,R=hand+1)
        away = [0.,.14,0.]
        back = [0.,-.1,0.]
        def check(points,root="L10"):
            return hand_shell_penetrations(frame,points,[root,"Y0"])
        self.assertEqual(check([hand[10],away]),[])
        self.assertTrue(check([hand[10],away],"R10"))
        self.assertTrue(check([hand[10],back]))
        self.assertEqual(check([hand[10],away,hand[10]])[0]["segment"],1)
        self.assertEqual(check([hand[10],hand[10],away]),[])

    def test_subframe_collision_in_interpolated_and_drawn_paths(self):
        frames = []
        for i,z in enumerate((-.06,.06)):
            left = open_hand()+[0.,0.,z]
            right = open_hand()
            right += [-.2,.06,.003]-right[10]
            body = np.full((17,3),1.)
            body[9:11] = left[0],right[0]
            frames.append(dict(t=i*.04,body=body.tolist(),L=left.tolist(),R=right.tolist(),
                               balls=[[.2,.06,.003]],axes=[[0,0,1]],strings=[["R10","Y0"]]))
        clip = Motion(version="yoyo/4",name="掌面",division="1A",source="agent",fps=25,duration=.08,
                      frames=frames,steps=[dict(t=0,title="过掌",note="仅在帧间穿过掌面")])
        report = diagnose(clip,substeps=2,at=[.02])
        self.assertEqual(report["handShellReview"],[])
        self.assertEqual(report["penetrationReview"],[])
        self.assertNotIn("handShellCollisions",summary(clip)["issues"])
        self.assertEqual(summary(clip,geometry=True)["issues"]["handShellCollisions"],[])
        for row in (report["subframes"],report["ballSurface"],report["player"][0]):
            hit, = row["handShellPenetrations"]
            self.assertEqual((hit["cord"],hit["side"]),(0,"L"))
            self.assertLess(hit["clearanceMm"],0.)
        self.assertTrue(report["player"][0]["cordHandShellPenetrations"])
        for frame in clip.frames:
            frame.L = list(map(tuple,open_hand()))
            frame.body[9] = frame.L[0]
        self.assertEqual(diagnose(clip)["handShellReview"],[0,1])
        issues = summary(clip,geometry=True)["issues"]
        self.assertEqual(issues["handShellCollisions"],[0,1])
        self.assertEqual(issues["penetrationFrames"],[])
