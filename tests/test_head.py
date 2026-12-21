import unittest

import numpy as np

from copycat.analysis.analyze import analyze
from copycat.physics.armcord import head_gaps
from copycat.physics.collision import ball_radius, head_depth, separate
from copycat.checks.diagnostics import player_checks
from copycat.checks.quality import rig_metrics
from copycat.motion import ROOT, RIG, CORD_RADIUS, reference


class HeadContact(unittest.TestCase):
    def test_segment_through_center_and_repeated_node(self):
        body = np.zeros((17,3))
        p = np.array([[-.2,0,0],[.2,0,0],[.2,0,0]])
        gap,u,normal = head_gaps(body,p)
        self.assertAlmostEqual(gap[0],-RIG["headRadius"]-CORD_RADIUS)
        self.assertAlmostEqual(u[0],.5)
        self.assertGreater(gap[1],0)
        np.testing.assert_allclose(normal[0],[0,1,0])

    def test_fast_sweep_relative_to_moving_head(self):
        body = np.zeros((2,17,3))
        body[1,3:5] = [.1,.1,.06]
        centers = np.array([[-.6,0,0],[.7,.1,0]])
        for radius in (ball_radius("1A"),.01):
            z = head_depth(body,centers,radius)
            np.testing.assert_allclose(z-body[:,3,2],RIG["headRadius"]+radius+.004)

    def test_pass_to_rear_clears_head_before_switching_depth(self):
        frames = []
        for i,u in enumerate(np.linspace(0,1,31)):
            body = np.zeros((17,3))
            body[5,0] = .1975*np.cos(u*np.pi)
            body[6,0] = -body[5,0]
            body[3:5,1] = .17
            frames.append(dict(t=i/30,body=body,L=np.zeros((21,3)),R=np.zeros((21,3)),
                               balls=[[1.4*(u-.45),.17,.35-.7*u]]))
        separate(frames,"1A")
        ball = np.array([f["balls"][0] for f in frames])
        self.assertGreater(ball[0,2],.2)
        self.assertLess(ball[-1,2],-.2)
        self.assertLess(abs(np.diff(ball[:,2])).max(),.1)
        sweep = np.linspace(ball[:-1],ball[1:],21)
        gap = np.linalg.norm(sweep-[0,.17,0],axis=2)
        self.assertGreater(gap.min(),RIG["headRadius"]+ball_radius("1A"))

    def test_silver_turn(self):
        video = ROOT/"tests"/"video_test"/"7d365370a03ae4e420d798d961445a78.mp4"
        if not video.exists():
            self.skipTest("Silver-ball take absent")
        clip = analyze(video)
        self.assertEqual((clip.source,clip.fps,len(clip.frames)),("agent",30,147))
        frames = clip.model_dump()["frames"]
        rig = rig_metrics(frames)
        for side in ("L","R"):
            self.assertLess(rig[side]["wristBendDeg"]["max"],90)
            self.assertLess(rig[side]["elbowStepMm"]["max"],100)
        self.assertEqual([reference(k) for k in frames[135]["strings"][0] if reference(k)],
                         ["R10","L7","Y0"])
        # Both the axle strand and the span between the hands cross the
        # face in projection. Inspect the actual bearing-adjusted player.
        times = [ms/1000 for ms in range(4400,4867)]
        rows = player_checks(frames,times,division=clip.division)
        self.assertEqual(rows[100]["between"],[135,135])
        for row in rows:
            self.assertGreater(row["cordHeadClearanceMm"],0,row)
            self.assertGreater(row["surfaceHeadClearanceMm"],0,row)
            self.assertGreater(row["ballHeadClearanceMm"],0,row)
            self.assertGreater(min(row["armClearanceMm"].values()),0,row)
            self.assertGreater(row["shellClearanceMm"],0,row)
            self.assertGreaterEqual(row["unresolved"],0.)
            self.assertAlmostEqual(row["length"]+row["unresolved"],1.14,delta=.00001)
