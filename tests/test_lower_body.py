"""Whole-segment clearance on the waist, pelvis and articulated legs."""
import unittest

import numpy as np

from copycat.motion import CORD_RADIUS, RIG
from copycat.physics.armcord import (LOWER_BODY, TORSO, BodyProjectionError,
                                     body_gaps, lower_body_gaps, project, swept_contacts, thigh_arc)
from copycat.physics.cord import anchor, arc
from copycat.physics.torso import chest_frame


TURN = np.array([[0.,0.,-1.],[0.,1.,0.],[1.,0.,0.]])


def standing():
    body = np.zeros((17,3))
    body[3:5,1] = .18
    for i,sign in enumerate((1,-1)):
        body[5+i,0] = sign*RIG["shoulders"]/2
        body[7+i] = [sign*.4,-.18,0.]
        body[9+i] = [sign*.5,-.3,0.]
        body[11+i::2,0] = sign*.11
        body[11+i::2,1] = [-.5,-.94,-1.38]
    return body


class LowerBodyContact(unittest.TestCase):
    def test_toe_follows_ankle_and_pelvis_through_the_turn(self):
        for turn in (np.eye(3),TURN):
            for i,sign in enumerate((1,-1)):
                with self.subTest(side=i,turn=turn[0]):
                    body = standing()@turn
                    angle = sign*RIG["shoeYaw"]
                    forward = np.array([np.sin(angle),0.,np.cos(angle)])@turn
                    across = np.cross([0.,1.,0.],forward)
                    toe = body[15+i]+forward*(RIG["shoeOffsetZ"]+RIG["shoeRadii"][2])
                    for delta in (-.008,.008):
                        strand = toe+forward*delta+np.outer([-.09,.09],across)
                        gaps,u,normal = lower_body_gaps(body,strand,chest_frame(body))
                        self.assertAlmostEqual(gaps[i-4,0],delta-CORD_RADIUS)
                        self.assertAlmostEqual(u[i-4,0],.5)
                        np.testing.assert_allclose(normal[i-4,0],forward,atol=1e-12)
                        self.assertGreater(gaps[:8,0].min(),0)
                    body[15+i] = body[13+i]
                    gaps = lower_body_gaps(body,strand,chest_frame(body))[0]
                    self.assertTrue(np.isposinf(gaps[i-4,0]))

    def test_pelvis_follows_hips_and_waist_follows_shoulders(self):
        for shell,bones,row,height in (
                ("pelvisRadii",slice(11,17),-2,-.5),
                ("waistRadii",slice(5,7),-1,RIG["waistOffsetY"])):
            with self.subTest(shell=shell):
                body = standing()
                long,_,short = RIG[shell]
                depth = (long+short)/2
                p = np.array([[-.25,height,depth],[.25,height,depth]])
                before = lower_body_gaps(body,p,chest_frame(body))[0]
                self.assertAlmostEqual(before[row,0],depth-short-CORD_RADIUS)
                body[bones] = body[bones]@TURN
                lower = lower_body_gaps(body,p,chest_frame(body))
                for full,part in zip(body_gaps(body,p),lower,strict=True):
                    np.testing.assert_allclose(full[LOWER_BODY],part)
                gaps,u,normal = lower
                self.assertAlmostEqual(gaps[row,0],depth-long-CORD_RADIUS)
                self.assertAlmostEqual(u[row,0],.5)
                np.testing.assert_allclose(normal[row,0],[0,0,1],atol=1e-12)

    def test_clear_endpoints_can_hide_a_thigh_knee_or_shin_crossing(self):
        body = standing()
        for side in (0,1):
            hip,knee,ankle = body[11+side::2]
            for center in ((hip+knee)/2,knee,(knee+ankle)/2):
                with self.subTest(center=center):
                    a,b = center+np.array([[0.,0.,-.2],[0.,0.,.2]])
                    # The two zero-length edges independently probe the ends.
                    path = np.array([a,a,b,b])
                    gaps,u,normal = body_gaps(body,path)
                    self.assertGreater(gaps[:,[0,2]].min(),0.)
                    self.assertGreater(gaps[TORSO].min(),0.)
                    hit = gaps[:,1].argmin()
                    self.assertIn(hit,range(LOWER_BODY.start,LOWER_BODY.stop))
                    self.assertLess(gaps[hit,1],0.)
                    self.assertAlmostEqual(u[hit,1],.5)
                    self.assertAlmostEqual(np.linalg.norm(normal[hit,1]),1.)

    def test_leg_bulge_includes_cord_radius_then_tapers(self):
        body = standing()
        for joint,shell in ((11,"thighRadii"),(14,"shinRadii")):
            start,end = body[joint],body[joint+2]
            radius = RIG[shell][0]+CORD_RADIUS
            path = start+.2*(end-start)+np.array([[-.04,0.,radius],[.04,0.,radius]])
            with self.subTest(shell=shell):
                self.assertAlmostEqual(body_gaps(body,path)[0][LOWER_BODY].min(),0.)
                self.assertLess(body_gaps(body,path-[0,0,CORD_RADIUS])[0][LOWER_BODY].min(),0.)
                distal = path+.6*(end-start)
                self.assertGreater(body_gaps(body,distal)[0][LOWER_BODY].min(),0.)

    def test_lifted_thigh_wrap_clears_a_turned_leg_in_both_directions(self):
        body = standing()
        body[[13,15]] = body[11]+[[0.,0.,.44],[0.,-.44,.44]]
        for rotation in (np.eye(3),TURN,np.diag([-1.,1.,-1.])):
            pose = body@rotation
            path = thigh_arc(pose,"L","R",.59)
            np.testing.assert_allclose(thigh_arc(pose,"L","L",.59),path[::-1],atol=1e-12)
            self.assertLess(path[len(path)//2,1],pose[11,1])
            self.assertGreater(body_gaps(pose,path)[0].min(),0.)

    def test_missing_lower_body_does_not_create_a_contact_at_the_origin(self):
        body = np.zeros((17,3))
        path = np.array([[-.1,0.,0.],[.1,0.,0.]])
        self.assertTrue(np.isposinf(body_gaps(body,path)[0][LOWER_BODY]).all())

    def test_moving_shin_intersects_a_free_strand_only_between_samples(self):
        frames = []
        path = np.array([[0.,-1.1,0.],[.22,-1.1,0.]])
        for i,z in enumerate((-.08,.08)):
            body = standing()
            body[[13,15],2] = z
            self.assertGreater(body_gaps(body,path)[0].min(),0.)
            right = [[-.10,-1.1,0.]]*21
            right[10] = path[0].tolist()
            frames.append(dict(t=i/30,body=body.tolist(),R=right,L=[[.45,0.,0.]]*21,
                               balls=[[.4,.1,.2]],strings=[["R10",path[-1].tolist()]]))
        gap,u,fraction,_ = swept_contacts(frames,[0],"4A",steps=4)[0]
        self.assertLess(gap,0.)
        self.assertAlmostEqual(u,.5)
        self.assertAlmostEqual(fraction,.5)

    def test_projection_respects_fixed_ends_and_available_length(self):
        body = standing()
        for center,width in (([0.,-.5,.08],.25),([.11,-.72,.035],.11),([-.11,-1.15,.03],.1)):
            with self.subTest(center=center):
                path = np.linspace([-width,0.,0.],[width,0.,0.],8)+center
                self.assertLess(body_gaps(body,path)[0][LOWER_BODY].min(),0.)
                f = dict(t=0.,body=body,R=[path[0]]*21,L=[],balls=[path[-1]],
                         strings=[["R10","Y0"]])
                budget = 2*width+.1
                with self.assertRaises(BodyProjectionError):
                    project(f,budget=budget)
                f["strings"][0][1:1] = path[1:-1].tolist()
                project(f,budget=budget)
                solved = np.array([anchor(f,k) for k in f["strings"][0]])
                np.testing.assert_array_equal(solved[[0,-1]],path[[0,-1]])
                self.assertLessEqual(arc(solved)[-1],budget+1e-6)
                self.assertGreater(body_gaps(body,solved)[0].min(),.00298)
