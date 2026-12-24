import unittest

import numpy as np

from copycat.physics.armcord import TORSO, body_gaps, elbow_arc, head_gaps, nape_arc
from copycat.physics.collision import ball_radius, head_depth, separate
from copycat.checks.diagnostics import nape_crossings
from copycat.motion import RIG, CORD_RADIUS


class HeadContact(unittest.TestCase):
    def test_chest_and_shoulders_follow_a_turn_and_check_whole_edges(self):
        body = np.zeros((17,3))
        body[3:5] = [0,.182,.087]
        body[5,0],body[6,0] = .19,-.19
        body[11:13,1] = -.49
        points = np.array([[-.23,-.085,0],[.23,-.085,0]])
        turn = np.array([[0,0,-1],[0,1,0],[1,0,0]])
        for rotation in (np.eye(3),turn):
            def margin(p):
                return body_gaps(body@rotation,p@rotation)[0][TORSO].min()
            self.assertLess(margin(points),0)
            self.assertGreater(margin(points+[0,0,.13]),0)
            self.assertLess(margin(np.array([[.19,.074,-.04],[.19,.074,.04]])),0)
            self.assertGreater(margin(nape_arc(body,"R",0)),0)

    def test_elbow_guide_follows_specified_arm_and_face(self):
        body = np.zeros((17,3))
        body[8] = [-.24,-.1,.32]
        body[10] = [-.1,-.35,.2]
        path = elbow_arc(body,"R","back")
        self.assertLess(path[0,2],body[8,2])
        self.assertGreater(path[-1,2],body[8,2])
        self.assertLess(path[:,0].min(),body[8,0]-.05)
        self.assertGreater(elbow_arc(body,"R","front")[0,2],body[8,2])

    def test_neck_blocks_a_segment_below_the_head(self):
        body = np.zeros((17,3))
        body[3:5,1] = .18
        body[5,0],body[6,0] = .2,-.2
        body[7:11] = body[[5,6,5,6]]-[0,.25,0]
        path = np.array([[-.105,.035,0],[.105,.035,0]])
        gaps,u,normals = body_gaps(body,path)
        self.assertGreater(gaps[-1,0],0)
        self.assertGreater(gaps[:-2].min(),0)
        self.assertAlmostEqual(gaps[-2,0],-RIG["neckRadius"]-CORD_RADIUS)
        self.assertAlmostEqual(u[-2,0],.5)
        self.assertAlmostEqual(abs(normals[-2,0,2]),1.)

    def test_nape_follows_the_shoulder_turn_and_clears_the_crown(self):
        body = np.zeros((17,3))
        body[3:5,1] = .15
        body[5,0],body[6,0] = .2,-.2
        path = nape_arc(body,"R",0)
        self.assertLess(path[0,0],0)
        self.assertLess(path[len(path)//2,2],-RIG["neckRadius"])
        np.testing.assert_allclose(nape_arc(body,"L",0),path[::-1],atol=1e-10)
        rotation = np.diag([-1.,1.,-1.])
        np.testing.assert_allclose(nape_arc(body@rotation,"R",0),path@rotation)
        self.assertGreater(nape_crossings(body,path)[0],RIG["neckRadius"]*1000)
        self.assertEqual(nape_crossings(body,path),nape_crossings(body@rotation,path@rotation))
        self.assertLess(nape_crossings(body,path*[1,1,-1])[0],0)
        for lift in np.linspace(0,1,21):
            arc = nape_arc(body,"R",lift)
            self.assertGreater(body_gaps(body,arc)[0][-2:].min(),0)
        self.assertGreater(arc[:,1].max(),.15+RIG["headRadius"])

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
