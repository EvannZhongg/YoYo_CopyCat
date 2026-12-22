"""Thickness and whole-edge checks on a hand beside a straight thigh."""
import unittest

import numpy as np

from copycat.motion import CORD_RADIUS, GEOMETRY, RIG
from copycat.physics.armcord import forearm_lower_gaps, hand_lower_gaps, lower_body_gaps
from copycat.physics.torso import chest_frame


class HandLowerContact(unittest.TestCase):
    def setUp(self):
        self.body = np.zeros((17,3))
        self.body[5:7,0] = [.2,-.2]
        self.body[11:17:2] = [[.11,-.5,0],[.11,-.94,0],[.11,-1.38,0]]
        self.body[12:17:2] = [[-.11,-.5,0],[-.11,-.94,0],[-.11,-1.38,0]]
        self.shell = RIG["handShell"]
        self.margin = .025
        self.wrist = np.array([.11,-.59,RIG["thighRadii"][0]+self.margin])
        self.body[9] = self.wrist
        self.body[7] = self.wrist-[0,.25,0]
        self.hand = np.tile(self.wrist,(21,1))
        self.hand[1:,1] += RIG["palm"]
        self.hand[5,0] += self.shell["palmSpread"]/2
        self.hand[17,0] -= self.shell["palmSpread"]/2

    def test_object_radius_applies_to_legs_and_ellipsoids_once(self):
        p = self.wrist+np.array([[-.12,0,0],[.12,0,0],[.12,.2,0]])
        basis = chest_frame(self.body)
        baseline = lower_body_gaps(self.body,p,basis,radius=0.)[0]
        for r in (CORD_RADIUS, np.array([.01,.02])):
            actual = lower_body_gaps(self.body,p,basis,radius=r)[0]
            np.testing.assert_allclose(actual,baseline-r)
        np.testing.assert_allclose(lower_body_gaps(self.body,p,basis)[0],baseline-CORD_RADIUS)

    def test_phalanges_cover_the_middle_but_do_not_join_unrelated_digits(self):
        a,b = self.wrist+np.array([[-.16,0,-.022],[.16,0,-.022]])
        self.hand[1:5] = a
        self.hand[5:] = b
        gaps = hand_lower_gaps(self.body,self.hand)
        self.assertGreater(gaps[0,:15].min(),0.)
        self.hand[7] = a
        gaps = hand_lower_gaps(self.body,self.hand)
        r = GEOMETRY["fingerRadiiMm"][1]/1000
        self.assertAlmostEqual(gaps[0,4],self.margin-.022-r)
        self.assertAlmostEqual(gaps[0,5],self.margin-.022-r*self.shell["tipScale"])

    def test_wrist_bands_thumb_and_rotating_palm_use_rendered_thickness(self):
        gaps = hand_lower_gaps(self.body,self.hand)[0]
        self.assertAlmostEqual(gaps[15],self.margin-self.shell["wristRadii"][2])
        self.assertAlmostEqual(gaps[16],self.margin-self.shell["thumbRadius"])
        np.testing.assert_allclose(gaps[17:19],self.margin-np.array(self.shell["bandRadii"]))
        radius = max(row[0] for row in self.shell["palmProfile"])
        self.assertAlmostEqual(gaps[19:].min(),self.margin-radius*self.shell["depthScale"])
        self.assertGreater(gaps[19:].min(),0.)
        self.hand[[5,17]] = self.hand[9]+np.array([[0,0,1],[0,0,-1]])*self.shell["palmSpread"]/2
        turned = hand_lower_gaps(self.body,self.hand)[0]
        self.assertAlmostEqual(turned[19:].min(),self.margin-radius)
        self.assertLess(turned[19:].min(),0.)

    def test_absent_lower_body_does_not_create_a_contact(self):
        self.assertTrue(np.isposinf(hand_lower_gaps(np.zeros_like(self.body),self.hand)).all())
        self.assertTrue(np.isposinf(forearm_lower_gaps(np.zeros_like(self.body),"R")).all())

    def test_forearm_sweeps_the_shell_between_clear_joints(self):
        # Elbow and wrist are both clear, the middle of the shaft intersects.
        self.body[[8,10]] = self.wrist+[[-.19,0.,0.],[.19,0.,0.]]
        gaps = forearm_lower_gaps(self.body,"R")[0]
        self.assertGreater(gaps[0],0.)
        self.assertLess(gaps[1:].min(),0.)
        # Place the widest ring over the thigh. The forearm radius is
        # independent of the larger arm envelope used for cord projection.
        t = next(y+.5 for a,b,y in RIG["limbShell"]["outer"] if (a,b)==(1,0))
        self.body[[8,10]] = self.wrist+np.array([[-t,0.,0.],[1-t,0.,0.]])*RIG["forearm"]
        self.assertAlmostEqual(forearm_lower_gaps(self.body,"R")[0].min(),
                               self.margin-RIG["forearmRadii"][0])
