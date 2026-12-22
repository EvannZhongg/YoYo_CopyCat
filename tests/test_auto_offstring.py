"""Offstring estimates must distinguish the loose end from an axle visit."""
import unittest

import numpy as np

from copycat.analysis.analyze import chapters, lift, offstring_contacts, tracks
from copycat.checks.diagnostics import player_checks
from copycat.motion import Motion, one_contact_change
from copycat.physics.length import path_length


def pose(x=.05, y=-.15, span=.65, confidence=.9):
    return dict(R=[[0.,0.,0.]]*21, L=[[span,0.,0.]]*21, balls=[[x,y,0.]],
                strings=[["R10","L7"]], confidence=[confidence])


def routes(frames, cues, *, exposures=None, lengths=None):
    track = [(i,0) for i in range(len(frames))]
    rays = [{p:c} if c else {} for p,c in zip(track,cues,strict=True)]
    offstring_contacts(frames,"4A",track,rays,exposures,lengths)
    return [f["strings"][0] for f in frames]


class AutoOffstring(unittest.TestCase):
    def test_initial_grasp_precedes_nearer_hand_during_flight(self):
        points = np.zeros((12,133,2))
        points[:,100,0],points[:,121,0] = 100,0
        for side,start,end in (("R",15,98),("L",85,2)):
            observations = [[(.95,np.array([x,2.]))] for x in [start]*2+[end]*10]
            _,grip = tracks(observations,points,np.full(12,100.),"4A",[{} for _ in points])
            self.assertEqual(grip,side)

    def test_reach_uses_both_legs_of_the_v(self):
        rays = [(1.,1.,0.)]*2
        # A short first leg is reachable even when adding the hand span
        # to the second leg would incorrectly reject the catch.
        self.assertEqual(routes([pose(),pose()],rays,lengths=[.85]),[["R10","Y0","L7"]]*2)
        for lengths,frames in (([.72],[pose(),pose()]),(None,[pose(.15,-.61,.3) for _ in rays])):
            self.assertTrue(all("Y0" not in p for p in routes(frames,rays,lengths=lengths)))

    def test_no_catch_on_held_ball_flight_or_duplicate_exposure(self):
        for sample in (dict(x=0.,y=-.02),dict(y=.3),dict(confidence=0.)):
            paths = routes([pose(**sample),pose(**sample)],[(1.,1.,1.)]*2)
            self.assertEqual(paths,[["R10","L7"]]*2)
        paths = routes([pose() for _ in range(3)],[(1.,1.,1.)]*2+[(0.,0.,1.)],exposures=[0,0,2])
        self.assertEqual(paths,[["R10","L7"]]*3)

    def test_bridge_survives_ball_loss(self):
        frames = [pose(confidence=0.) for _ in range(3)]
        offstring_contacts(frames,"4A",[(0,0)]*3,[{None:(0.,0.,1.)}]*2+[{}],None,None)
        self.assertEqual([f["strings"][0] for f in frames],[["R10","L7"]]*3)

    def test_pickup_and_release_of_tip_and_axle_are_separate(self):
        frames = [pose(span=.8),pose(span=.3),pose(span=.3),pose(span=.3),pose(span=.8)]
        paths = routes(frames,[(1.,1.,1.)]*5,lengths=[.55])
        self.assertEqual(paths[1:4],[["R10","L7"],["R10","Y0","L7"],["R10","L7"]])
        self.assertIsInstance(paths[0][-1],list)
        self.assertIsInstance(paths[-1][-1],list)
        contacts = [[k for k in p[1:] if isinstance(k,str)] for p in paths]
        self.assertTrue(all(one_contact_change(a,b) for a,b in zip(contacts,contacts[1:])))
        self.assertTrue(all(path_length(f,p)<=.55 for f,p in zip(frames,paths)))

    def test_one_interior_axle_visit_is_a_mount(self):
        frames = [dict(pose(),t=i/30) for i in range(4)]
        routes(frames,[(1.,1.,1.)]*4)
        self.assertEqual(chapters(frames,30)[0]["title"],"疑似搭绳")

    def test_flight_and_catch_share_material_without_winding(self):
        points = np.zeros((4,133,2))
        points[:,5,0],points[:,6,0] = 50,-50
        points[:,7],points[:,8] = [70,38],[-70,38]
        points[:,9],points[:,10] = [35,45],[-35,45]
        points[:,11],points[:,12] = [20,130],[-20,130]
        track = np.array([[0,-70],[0,-35],[0,95],[0,100]])
        frames = lift(points,np.ones((4,133)),[(track,np.ones(4))],[100]*4,
                      [0,.04,.08,.12],"4A","R",[{tuple(p):(1.,1.,1.)} for p in track],
                      cord_lengths=[1.1])
        clip = Motion(version="yoyo/3",division="4A",name="test",fps=25,duration=.16,
                      frames=frames,steps=chapters(frames,25),source="estimate")
        for i,frame in enumerate(clip.frames):
            self.assertEqual(frame.strings[0].count("Y0"),int(i>=2))
            self.assertEqual(frame.strings[0][-1]["joint"],"L7")
            self.assertEqual(frame.phase,["normal"])
            self.assertEqual(frame.wound,[0.])
            self.assertAlmostEqual(frame.cord_length(0),1.1,places=5)
        flight,catch = player_checks(frames,[.02,.1],division="4A")
        self.assertEqual(flight["mountAnglesDeg"],[None])
        self.assertIsNotNone(catch["mountAnglesDeg"][0])
