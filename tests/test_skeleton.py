import unittest

import numpy as np

from copycat.physics.collision import finger_midpoints
from copycat.motion import RIG
from copycat.rig.skeleton import ANKLE_Y, HIPS, SHIN, THIGH, TORSO, reconstruct_body, solve_arm


class Skeleton(unittest.TestCase):
    def setUp(self):
        # Short, cropped shin detections and a hand extending towards camera.
        self.xy = np.zeros((12,17,2))
        self.xy[:,[0,3,4]] = [[.016,.13],[.092,.165],[-.058,.179]]
        self.xy[:,5:] = [[.17,-.012],[-.17,.012],[.22,-.24],[-.23,-.22],
                         [.13,-.15],[-.14,-.15],[.088,-.468],[-.088,-.473],
                         [.135,-.776],[-.146,-.789],[.146,-.915],[-.197,-.93]]
        self.scores = np.ones((len(self.xy),17))

    def check_lengths(self, body):
        self.assertTrue(np.isfinite(body).all())
        for j,k,length in [(1,2,.064),(3,4,.176),(5,6,RIG["shoulders"]),
                           (5,7,RIG["upperArm"]),(6,8,RIG["upperArm"]),
                           (7,9,RIG["forearm"]),(8,10,RIG["forearm"]),
                           (11,12,HIPS),(11,13,THIGH),(12,14,THIGH),
                           (13,15,SHIN),(14,16,SHIN)]:
            np.testing.assert_allclose(np.linalg.norm(body[:,j]-body[:,k],axis=1),
                                       length,atol=1e-10)
        hips = body[:,11:13].mean(1)
        np.testing.assert_allclose(np.linalg.norm(hips,axis=1),TORSO)

    def test_unobserved_ankles_and_rigid_head(self):
        self.xy[:,0,0] += np.linspace(-.035,.035,len(self.xy))
        self.xy[:,15:,0] += np.where(np.arange(len(self.xy))[:,None]%2,.1,-.1)
        body = reconstruct_body(self.xy,self.scores)
        self.check_lengths(body)
        np.testing.assert_allclose(body[:,15:17,1],ANKLE_Y)
        np.testing.assert_allclose(np.diff(body[:,15:17],axis=0),0.,atol=1e-10)
        self.assertTrue((body[:,13:15,2]>body[:,15:17,2]).all())
        self.assertGreater(np.ptp(body[:,0,0]),.03)

    def test_missing_joints_do_not_collapse_or_flip(self):
        ref = reconstruct_body(self.xy,self.scores)
        self.scores[4:7] = 0.
        self.xy[4:7] = 2.
        result = reconstruct_body(self.xy,self.scores)
        np.testing.assert_allclose(result,ref,atol=1e-10)
        self.check_lengths(reconstruct_body(self.xy,np.zeros_like(self.scores)))

    def test_grip_and_rigid_hand_survive_wrist_projection(self):
        body = reconstruct_body(self.xy,self.scores,yaw=np.zeros(len(self.xy)))
        for side,wr,sign in (("L",9,1),("R",10,-1)):
            # The proposed wrist starts inside the chest. Rotate the whole
            # hand around the measured finger until the wrist is outside.
            hand = np.zeros((len(body),3,3))
            hand[:,1:] = [[.012*sign,-.106,.107],[.03*sign,-.094,.113]]
            target = np.tile([.138*sign,-.385,.18],(len(body),1))
            solved = solve_arm(body,hand,1,target,side)
            np.testing.assert_allclose(solved[:,1],target,atol=1e-9)
            np.testing.assert_allclose(solved[:,0],body[:,wr])
            def distances(points):
                return np.linalg.norm(points[:,None]-points[:,:,None],axis=3)
            np.testing.assert_allclose(distances(solved),distances(hand),atol=1e-9)
            gap = (body[:,wr,0]/.249)**2+(body[:,wr,2]/.173)**2
            self.assertGreater(gap.min(),1.)
        self.check_lengths(body)

    def test_full_extension_uses_hand_reach(self):
        body = reconstruct_body(self.xy,self.scores)
        hand = np.zeros((len(body),2,3))
        hand[:,1] = [.09,0.,.08]
        goal = body[:,5]+[0.,0.,.68]
        result = solve_arm(body,hand,1,goal,"L")
        np.testing.assert_allclose(result[:,1],goal,atol=1e-10)
        self.check_lengths(body)

    def test_collision_samples_never_bridge_digits(self):
        hand = np.zeros((21,3))
        hand[:,0] = np.arange(21)
        expected = np.array([1.5,2.5,3.5,5.5,6.5,7.5,9.5,10.5,11.5,
                             13.5,14.5,15.5,17.5,18.5,19.5])
        np.testing.assert_equal(finger_midpoints(hand)[:,0],expected)
        np.testing.assert_equal(finger_midpoints(hand[None])[0,:,0],expected)
