import unittest

import numpy as np

from copycat.analysis.analyze import filter_points
from copycat.demo import hand as demo_hand
from copycat.physics.collision import finger_midpoints
from copycat.physics.torso import arm_torso_gap
from copycat.motion import RIG
from copycat.rig.skeleton import (ANKLE_Y, HIPS, SHIN, THIGH, TORSO, normalize,
                                  arm_scale, lift_leg, palm_axis, reconstruct_body, solve_arm)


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

    def test_leg_lift_blends_both_links_and_preserves_unmarked_stance(self):
        standing = reconstruct_body(self.xy,self.scores)
        for side,hip in (("L",11),("R",12)):
            body = standing.copy()
            knee,ankle = hip+2,hip+4
            lift_leg(body,side,[[2,0,0,90,-30],[4,1,0,90,-30],
                                [6,1,90,90,0],[8,0,90,90,0]])
            self.check_lengths(body)
            outside = np.r_[0:3,8:len(body)]
            np.testing.assert_array_equal(body[outside],standing[outside])
            untouched = [j for j in range(17) if j not in (knee,ankle)]
            np.testing.assert_array_equal(body[:,untouched],standing[:,untouched])
            thigh = (body[:,knee]-body[:,hip])/THIGH
            shin = (body[:,ankle]-body[:,knee])/SHIN
            np.testing.assert_allclose(thigh[4],[0,0,1],atol=1e-10)
            np.testing.assert_allclose(shin[4],[0,-np.sqrt(.75),-.5],atol=1e-10)
            np.testing.assert_allclose(thigh[5],[np.sqrt(.5),0,np.sqrt(.5)],atol=1e-10)
            np.testing.assert_allclose(thigh[6],[1,0,0],atol=1e-10)
            np.testing.assert_allclose(shin[6],[0,-1,0],atol=1e-10)
            for directions in (thigh,shin):
                np.testing.assert_allclose(directions[3],normalize(directions[2]+directions[4]))

    def test_leg_heading_wrap_and_opposite_directions(self):
        body = reconstruct_body(self.xy,self.scores)
        lift_leg(body,"L",[[0,1,170,90,0],[2,1,-170,90,0]])
        np.testing.assert_allclose(body[1,13]-body[1,11],[0,0,-THIGH],atol=1e-10)
        body[0,14] = body[0,12]-[0,THIGH,0]
        body[0,16] = body[0,14]-[0,SHIN,0]
        lift_leg(body,"R",[[0,.5,0,180,-180]])
        np.testing.assert_allclose(body[0,14]-body[0,12],[0,0,THIGH],atol=1e-10)
        np.testing.assert_allclose(body[0,16]-body[0,14],[0,0,-SHIN],atol=1e-10)
        self.check_lengths(body)

    def test_complete_rotations_preserve_front_view_and_reach(self):
        yaw = np.deg2rad(np.linspace(-135,135,len(self.xy)))
        front = np.zeros(len(self.xy))
        reference = reconstruct_body(self.xy,self.scores,yaw=yaw)
        scale = arm_scale(self.xy,self.scores,front)
        for turn in (-2*np.pi,2*np.pi,4*np.pi):
            result = reconstruct_body(self.xy,self.scores,yaw=yaw+turn)
            np.testing.assert_allclose(result,reference,atol=1e-10)
            self.assertAlmostEqual(arm_scale(self.xy,self.scores,front+turn),scale)

    def test_missing_joints_do_not_collapse_or_flip(self):
        ref = reconstruct_body(self.xy,self.scores)
        self.scores[4:7] = 0.
        self.xy[4:7] = 2.
        result = reconstruct_body(self.xy,self.scores)
        np.testing.assert_allclose(result,ref,atol=1e-10)
        self.check_lengths(reconstruct_body(self.xy,np.zeros_like(self.scores)))

    def test_repair_before_filtering_preserves_neighboring_shoulders(self):
        expected = self.xy.copy()
        self.xy[4:6,5] = np.nan
        self.xy[5,8] = 20.
        self.scores[5,8] = .1
        np.testing.assert_allclose(filter_points(self.xy,self.scores),expected)

    def test_turn_uses_shoulder_order_and_keeps_side_through_occlusion(self):
        for sign in (1,-1):
            xy = np.repeat(self.xy[:1],41,axis=0)
            yaw = np.linspace(0,np.pi,len(xy))
            xy[:,5,0] = .1975*np.cos(yaw)
            xy[:,6,0] = -xy[:,5,0]
            xy[:,0,0] = sign*.12*np.sin(yaw)
            scores = np.ones(xy.shape[:2])
            scores[17:24,0] = 0.
            body = reconstruct_body(xy,scores)
            self.check_lengths(body)
            self.assertLess(sign*body[20,5,2],-.17)
            self.assertLess(body[-1,5,0],-.18)
            self.assertLess(np.linalg.norm(np.diff(body[:,5],axis=0),axis=1).max(),.05)

    def test_folded_palm_is_rotated_as_one_piece(self):
        body = reconstruct_body(self.xy,self.scores)
        local = np.zeros((len(body),21,3))
        local[:,:,2] = -np.linspace(0,.16,21)
        target = body[:,5]+[0.,0.,.52]
        hand = solve_arm(body,local,0,target,"L")
        alignment = (palm_axis(hand)*normalize(body[:,9]-body[:,7])).sum(1)
        self.assertGreater(alignment.min(),.2)
        np.testing.assert_allclose(hand[:,0],target)
        np.testing.assert_allclose(np.linalg.norm(hand-hand[:,:1],axis=2),
                                   np.linalg.norm(local,axis=2))
        self.check_lengths(body)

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
            gap = arm_torso_gap(body,side)
            self.assertTrue(np.isfinite(gap).all())
            self.assertGreater(gap.min(),0.)
        self.check_lengths(body)

    def test_behind_back_grip_crosses_spine_without_wrist_flip(self):
        body = reconstruct_body(self.xy,self.scores,yaw=np.zeros(len(self.xy)))
        hand = np.zeros((len(body),2,3))
        hand[:,1] = [.0,-.04,.12]
        target = np.tile([.0,-.30,-.20],(len(body),1))
        target[:,0] = np.linspace(-.04,.04,len(body))
        solved = solve_arm(body,hand,1,target,"L")
        np.testing.assert_allclose(solved[:,1],target,atol=1e-9)
        self.assertLess(solved[:,0,2].max(),-.19)
        self.assertLess(np.linalg.norm(np.diff(solved[:,0],axis=0),axis=1).max(),.03)

    def test_full_extension_uses_hand_reach(self):
        body = reconstruct_body(self.xy,self.scores)
        hand = np.zeros((len(body),2,3))
        hand[:,1] = [.09,0.,.08]
        goal = body[:,5]+[0.,0.,.68]
        result = solve_arm(body,hand,1,goal,"L")
        np.testing.assert_allclose(result[:,1],goal,atol=1e-10)
        self.check_lengths(body)

    def test_turn_reopens_unreachable_wrist_instead_of_cutting_through_chest(self):
        # A monocular depth estimate puts the grip across the far shoulder.
        # Mirror the same turn and exercise both wrist and finger targets.
        for side,sign,wr in (("R",1,10),("L",-1,9)):
            yaw = sign*np.deg2rad(np.linspace(210,260,len(self.xy)))
            for index in (0,10):
                body = reconstruct_body(self.xy,self.scores,yaw=yaw)
                hand = np.repeat(demo_hand(np.zeros(3),sign,.4)[None],len(body),axis=0)
                goal = np.tile([-.24*sign,-.56,.27],(len(body),1))
                solved = solve_arm(body,hand,index,goal,side)
                np.testing.assert_allclose(solved[:,0],body[:,wr])
                for j,length in ((wr-2,"upperArm"),(wr,"forearm")):
                    np.testing.assert_allclose(np.linalg.norm(body[:,j]-body[:,j-2],axis=1),
                                               RIG[length],atol=1e-9)
                np.testing.assert_allclose(np.linalg.norm(np.diff(solved,axis=1),axis=-1),
                                           np.linalg.norm(np.diff(hand,axis=1),axis=-1))
                for u in np.linspace(0,1,17):
                    poses = (1-u)*body[:-1]+u*body[1:]
                    self.assertGreater(arm_torso_gap(poses,side).min(),0)

    def test_collision_samples_never_bridge_digits(self):
        hand = np.zeros((21,3))
        hand[:,0] = np.arange(21)
        expected = np.array([1.5,2.5,3.5,5.5,6.5,7.5,9.5,10.5,11.5,
                             13.5,14.5,15.5,17.5,18.5,19.5])
        np.testing.assert_equal(finger_midpoints(hand)[:,0],expected)
        np.testing.assert_equal(finger_midpoints(hand[None])[0,:,0],expected)
